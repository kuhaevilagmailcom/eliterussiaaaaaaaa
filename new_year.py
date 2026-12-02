"""Storage and controls for the website's single New Year giveaway.

No IP addresses are used for registration protection. Browser challenges are
short-lived; an administrator may not alter prizes or entrants after closing.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import re
from datetime import datetime, timedelta, timezone

import aiosqlite

NEW_YEAR_END = '2027-01-01T00:00:00+05:00'
NEW_YEAR_PLACES = 32
MAX_NEW_YEAR_PLACES = 99
ASSETS = '/static/site/giveaway/assets/'
LOCAL_TZ = timezone(timedelta(hours=5))


def now():
    return datetime.now(timezone.utc)


def iso(value):
    return value.astimezone(timezone.utc).isoformat()


def parse(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


async def settings(conn):
    row = await (await conn.execute(
        'SELECT end_at, prize_count FROM new_year_admin_settings WHERE id=1'
    )).fetchone()
    return {'end_at': row[0], 'prize_count': int(row[1])} if row else {
        'end_at': NEW_YEAR_END, 'prize_count': NEW_YEAR_PLACES}


async def editable(conn):
    s = await settings(conn)
    if now() >= parse(s['end_at']) or await (await conn.execute(
        'SELECT 1 FROM new_year_draw WHERE id=1')).fetchone():
        raise ValueError('Розыгрыш закрыт. Изменять условия и заявки уже нельзя.')
    return s


def default_prize(place):
    p = {'subtitle': f'Приз №{place}', 'pending': False, 'category': 'gifts'}
    if place == 1:
        return dict(p, title='Секретный приз', subtitle='Что внутри — пока секрет',
                    icon='mystery', secret=True)
    if place in (3, 9, 15, 22, 29):
        return dict(p, title='50 звёзд Telegram', icon='star', category='stars',
                    image=ASSETS+'stars.webp')
    if place in (5, 12, 18, 25, 31):
        return dict(p, title='Кола / Энергос', icon='gift', category='drinks',
                    image=ASSETS+'cola.webp')
    return dict(p, title='Мишка с подписью', icon='gift', image=ASSETS+'bear.webp')


def browser_digest(browser):
    return hashlib.sha256(browser.encode('ascii')).hexdigest()


class NewYearAdminMixin:
    async def init_new_year_admin(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.executescript("""
                CREATE TABLE IF NOT EXISTS new_year_admin_settings (
                    id INTEGER PRIMARY KEY CHECK(id=1), end_at TEXT NOT NULL,
                    prize_count INTEGER NOT NULL CHECK(prize_count BETWEEN 1 AND 99)
                );
                CREATE TABLE IF NOT EXISTS new_year_prize_overrides (
                    place INTEGER PRIMARY KEY CHECK(place BETWEEN 1 AND 99),
                    title TEXT, category TEXT, image BLOB, image_version TEXT
                );
                CREATE TABLE IF NOT EXISTS new_year_removed (
                    username_key TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
                    reason TEXT NOT NULL, removed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS new_year_challenges (
                    token TEXT PRIMARY KEY, browser_key TEXT NOT NULL, issued_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_ny_challenge_age ON new_year_challenges(issued_at);
                CREATE TABLE IF NOT EXISTS new_year_browser_entries (
                    browser_key TEXT NOT NULL, username_key TEXT NOT NULL, created_at INTEGER NOT NULL,
                    PRIMARY KEY(browser_key, username_key)
                );
                CREATE INDEX IF NOT EXISTS idx_ny_browser_age ON new_year_browser_entries(created_at);
                CREATE TABLE IF NOT EXISTS new_year_milestones (
                    threshold INTEGER PRIMARY KEY, sent_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS new_year_test_preview (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    expires_at TEXT NOT NULL, winners_json TEXT NOT NULL,
                    actor_id INTEGER NOT NULL
                );
            """)
            await conn.execute('BEGIN IMMEDIATE')
            await conn.execute('INSERT OR IGNORE INTO new_year_admin_settings VALUES (1,?,?)',
                               (NEW_YEAR_END, NEW_YEAR_PLACES))
            schema = await (await conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='new_year_slots'"
            )).fetchone()
            # Preserve any existing results; only widen this giveaway table.
            if schema and re.search(r'BETWEEN\s+1\s+AND\s+32\b', schema[0], re.I):
                await conn.execute('ALTER TABLE new_year_slots RENAME TO new_year_slots_old32')
                await conn.execute("""CREATE TABLE new_year_slots (
                    place INTEGER PRIMARY KEY CHECK(place BETWEEN 1 AND 99),
                    username_key TEXT UNIQUE, username TEXT, revision INTEGER NOT NULL DEFAULT 0
                )""")
                await conn.execute('INSERT INTO new_year_slots SELECT place,username_key,username,revision FROM new_year_slots_old32')
                await conn.execute('DROP TABLE new_year_slots_old32')
            await conn.commit()

    async def new_year_test_preview(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN')
            s = await settings(conn)
            if now() >= parse(s['end_at']) or await (await conn.execute(
                'SELECT 1 FROM new_year_draw WHERE id=1')).fetchone():
                return None
            row = await (await conn.execute(
                'SELECT expires_at,winners_json FROM new_year_test_preview WHERE id=1'
            )).fetchone()
            if not row or now() >= parse(row[0]):
                return None
            winners = json.loads(row[1])
            if len(winners) != s['prize_count']:
                return None
            return {'expires_at': row[0], 'winners': winners}

    async def new_year_enable_test(self, actor_id):
        """Generate synthetic winners in an isolated table, never in the real draw."""
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            s = await editable(conn)
            count = s['prize_count']
            expires = min(now()+timedelta(minutes=30), parse(s['end_at']))
            candidates = list(range(1, count+101))
            chosen = secrets.SystemRandom().sample(candidates, count)
            winners = [{'place': i, 'username': f'test_demo_{n:03d}', 'revision': 0}
                       for i,n in enumerate(chosen,1)]
            await conn.execute('INSERT OR REPLACE INTO new_year_test_preview VALUES (1,?,?,?)',
                               (iso(expires),json.dumps(winners),actor_id))
            await conn.commit()

    async def new_year_disable_test(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('DELETE FROM new_year_test_preview WHERE id=1')
            await conn.commit()

    async def new_year_test_reroll(self, actor_id):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            s = await editable(conn)
            row = await (await conn.execute(
                'SELECT expires_at,winners_json FROM new_year_test_preview WHERE id=1'
            )).fetchone()
            if not row or now() >= parse(row[0]):
                raise ValueError('Сначала включите тест.')
            winners = json.loads(row[1])
            if len(winners) != s['prize_count']:
                raise ValueError('Количество призов изменилось. Включите тест заново.')
            used = {w['username'] for w in winners}
            candidates = [f'test_demo_{i:03d}' for i in range(1,201)
                          if f'test_demo_{i:03d}' not in used]
            old = winners[0]['username']
            winners[0]['username'] = secrets.SystemRandom().choice(candidates)
            winners[0]['revision'] += 1
            await conn.execute('UPDATE new_year_test_preview SET winners_json=?,actor_id=? WHERE id=1',
                               (json.dumps(winners),actor_id))
            await conn.commit()
        return old,winners[0]['username']

    async def new_year_settings(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            return await settings(conn)

    async def new_year_catalog(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN')
            s = await settings(conn)
            rows = await (await conn.execute(
                'SELECT place,title,category,image_version FROM new_year_prize_overrides ORDER BY place'
            )).fetchall()
        overrides = {r[0]:r[1:] for r in rows}
        prizes = []
        for place in range(1, s['prize_count']+1):
            p = default_prize(place)
            if place in overrides:
                title, category, version = overrides[place]
                if title:
                    p['title'] = title
                if category:
                    p['category'] = category
                if version:
                    p['image'] = f'/api/public/giveaway/image/{place}?v={version}'
            prizes.append(p)
        return s, prizes

    async def new_year_prize_image(self, place):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            s = await settings(conn)
            if not 1 <= place <= s['prize_count']:
                return None
            row = await (await conn.execute(
                'SELECT image FROM new_year_prize_overrides WHERE place=?', (place,)
            )).fetchone()
            return row[0] if row and row[0] else None

    async def new_year_set_count(self, count):
        if not 1 <= count <= MAX_NEW_YEAR_PLACES:
            raise ValueError('Количество призов: от 1 до 99.')
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            await editable(conn)
            await conn.execute('UPDATE new_year_admin_settings SET prize_count=? WHERE id=1',(count,))
            await conn.commit()

    async def new_year_set_deadline(self, value):
        if not now()+timedelta(minutes=1) < value <= now()+timedelta(days=366):
            raise ValueError('Дата должна быть в будущем: от одной минуты до года.')
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            await editable(conn)
            await conn.execute('UPDATE new_year_admin_settings SET end_at=? WHERE id=1',(iso(value),))
            await conn.commit()

    async def new_year_set_prize(self, place, title=None, category=None, image=None, reset_image=False):
        if title is not None and not 1 <= len(title) <= 70:
            raise ValueError('Название: от 1 до 70 символов.')
        if category is not None and category not in ('stars','drinks','gifts'):
            raise ValueError('Категории: stars, drinks, gifts.')
        if image is not None and len(image)>1024*1024:
            raise ValueError('Изображение слишком большое.')
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            s = await editable(conn)
            if not 1 <= place <= s['prize_count']:
                raise ValueError('Такого места нет.')
            await conn.execute('INSERT OR IGNORE INTO new_year_prize_overrides(place) VALUES (?)',(place,))
            if title is not None:
                await conn.execute('UPDATE new_year_prize_overrides SET title=? WHERE place=?',(title,place))
            if category is not None:
                await conn.execute('UPDATE new_year_prize_overrides SET category=? WHERE place=?',(category,place))
            if image is not None or reset_image:
                await conn.execute('UPDATE new_year_prize_overrides SET image=?,image_version=? WHERE place=?',
                                   (None if reset_image else image, None if reset_image else secrets.token_hex(8),place))
            await conn.commit()

    async def new_year_remove(self, username, actor, reason='fake_application'):
        key = username.lower().lstrip('@')
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            await editable(conn)
            result=await conn.execute('DELETE FROM new_year_applications WHERE username_key=?',(key,))
            if not result.rowcount:
                raise ValueError('Заявка не найдена.')
            await conn.execute('INSERT OR REPLACE INTO new_year_removed VALUES (?,?,?,?)',
                               (key,actor,reason,iso(now())))
            await conn.commit()

    async def new_year_export_rows(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            return await (await conn.execute(
                'SELECT username,created_at,updated_at,submissions FROM new_year_applications ORDER BY created_at,username_key'
            )).fetchall()

    async def new_year_history(self, page=0, size=8):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            conn.row_factory=aiosqlite.Row
            total=(await (await conn.execute(
                "SELECT COUNT(*) FROM new_year_draw_history WHERE reason<>'initial'"
            )).fetchone())[0]
            page=max(0,min(page,max(0,(total-1)//size)))
            rows=await (await conn.execute(
                "SELECT * FROM new_year_draw_history WHERE reason<>'initial' ORDER BY id DESC LIMIT ? OFFSET ?",
                (size,page*size))).fetchall()
        return [dict(r) for r in rows],page,total

    async def new_year_pending_milestones(self):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            total=(await (await conn.execute('SELECT COUNT(*) FROM new_year_applications')).fetchone())[0]
            done={r[0] for r in await (await conn.execute('SELECT threshold FROM new_year_milestones')).fetchall()}
        return total,[v for v in (100,500,1000) if total>=v and v not in done]

    async def new_year_mark_milestone(self, threshold):
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('INSERT OR IGNORE INTO new_year_milestones VALUES (?,?)',(threshold,iso(now())))
            await conn.commit()

    async def new_year_issue_challenge(self,browser):
        stamp=int(now().timestamp())
        token=secrets.token_urlsafe(24)
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            await editable(conn)
            await conn.execute('DELETE FROM new_year_challenges WHERE issued_at<?',(stamp-600,))
            await conn.execute('DELETE FROM new_year_browser_entries WHERE created_at<?',(stamp-86400,))
            key=browser_digest(browser)
            count=(await (await conn.execute(
                'SELECT COUNT(*) FROM new_year_challenges WHERE browser_key=? AND issued_at>?',(key,stamp-60)
            )).fetchone())[0]
            if count>=6:
                raise ValueError('Слишком много попыток. Подождите минуту.')
            await conn.execute('INSERT INTO new_year_challenges VALUES (?,?,?)',
                               (token,key,stamp))
            await conn.commit()
        return token

    async def new_year_register_verified(self,username,token,browser):
        key=username.lower()
        stamp=int(now().timestamp())
        bkey=browser_digest(browser)
        async with aiosqlite.connect(self.path, timeout=15) as conn:
            await conn.execute('BEGIN IMMEDIATE')
            await editable(conn)
            challenge=await (await conn.execute(
                'SELECT issued_at FROM new_year_challenges WHERE token=? AND browser_key=?',(token,bkey)
            )).fetchone()
            if not challenge or not 1<=stamp-challenge[0]<=600:
                raise ValueError('Проверка формы истекла. Отправьте заявку ещё раз.')
            if await (await conn.execute('SELECT 1 FROM new_year_removed WHERE username_key=?',(key,))).fetchone():
                raise ValueError('Эта заявка отклонена организатором.')
            existed=await (await conn.execute(
                'SELECT 1 FROM new_year_applications WHERE username_key=?',(key,)
            )).fetchone()
            if not existed:
                count=(await (await conn.execute(
                    'SELECT COUNT(*) FROM new_year_browser_entries WHERE browser_key=? AND created_at>=?',
                    (bkey,stamp-86400))).fetchone())[0]
                if count>=3:
                    raise ValueError('Лимит новых заявок с этого браузера на сегодня.')
                await conn.execute('INSERT OR REPLACE INTO new_year_browser_entries VALUES (?,?,?)',(bkey,key,stamp))
                await conn.execute('INSERT INTO new_year_applications(username_key,username,created_at,updated_at) VALUES (?,?,?,?)',
                                   (key,username,iso(now()),iso(now())))
            else:
                await conn.execute('UPDATE new_year_applications SET submissions=submissions+1,updated_at=? WHERE username_key=?',(iso(now()),key))
            await conn.execute('DELETE FROM new_year_challenges WHERE token=?',(token,))
            total=(await (await conn.execute('SELECT COUNT(*) FROM new_year_applications')).fetchone())[0]
            await conn.commit()
        return not bool(existed),int(total)
