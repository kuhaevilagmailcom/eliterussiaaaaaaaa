"""Private Telegram admin controls for the New Year website."""
from __future__ import annotations

import asyncio
import html
import re
import secrets
from datetime import datetime
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

from aiogram import F
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from PIL import Image, ImageOps

from new_year import LOCAL_TZ, parse


def keyboard(rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=data) for label,data in row]
        for row in rows
    ])


def make_xlsx(rows):
    """Minimal real XLSX, inline strings prevent formula injection."""
    data=[('Telegram','Дата первой заявки (МГН)','Последнее обновление (МГН)','Отправок')]
    for username,created,updated,count in rows:
        data.append(('@'+username,parse(created).astimezone(LOCAL_TZ).strftime('%d.%m.%Y %H:%M:%S'),
                     parse(updated).astimezone(LOCAL_TZ).strftime('%d.%m.%Y %H:%M:%S'),str(count)))
    xml=[]
    for i,row in enumerate(data,1):
        cells=''.join(f'<c r="{chr(65+j)}{i}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>' for j,v in enumerate(row))
        xml.append(f'<row r="{i}">{cells}</row>')
    root='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel='http://schemas.openxmlformats.org/package/2006/relationships'
    off='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    types='http://schemas.openxmlformats.org/package/2006/content-types'
    buffer=BytesIO()
    with ZipFile(buffer,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',f'<Types xmlns="{types}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels',f'<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{off}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{root}" xmlns:r="{off}"><sheets><sheet name="Участники" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{off}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{root}"><cols><col min="1" max="1" width="32" customWidth="1"/><col min="2" max="3" width="30" customWidth="1"/><col min="4" max="4" width="14" customWidth="1"/></cols><sheetData>{"".join(xml)}</sheetData></worksheet>')
    return buffer.getvalue()


def compress_photo(raw):
    with Image.open(BytesIO(raw)) as im:
        if im.width*im.height>25_000_000:
            raise ValueError('Изображение слишком большое.')
        im=ImageOps.exif_transpose(im).convert('RGBA')
        im.thumbnail((512,512),Image.Resampling.LANCZOS)
        out=BytesIO()
        im.save(out,'WEBP',quality=84,method=4)
        return out.getvalue()


def register_ny_admin(router, db, has_access):
    async def msg_allowed(m):
        return m.chat.type=='private' and m.from_user and await has_access(m.from_user.id)

    async def cb_allowed(c):
        if not c.message or c.message.chat.type!='private' or not await has_access(c.from_user.id):
            await c.answer('Нет доступа',show_alert=True)
            return False
        return True

    back=[('Назад · НГ-заявки','admin:newyear:0')]
    tools_back=[('Назад · управление','admin:nytools')]

    async def screen(m, content, rows):
        await m.answer(content,reply_markup=keyboard(rows),parse_mode='HTML')

    @router.callback_query(F.data=='admin:nytools')
    async def tools(c):
        if not await cb_allowed(c): return
        await c.answer()
        s=await db.new_year_settings()
        date=parse(s['end_at']).astimezone(LOCAL_TZ).strftime('%d.%m.%Y %H:%M')
        await screen(c.message,f'🎄 <b>Управление розыгрышем</b>\nПризов: {s["prize_count"]}\nОкончание: {date} (МГН)\n\nИзменения доступны до окончания розыгрыша.',[
            [('🎁 Призы','admin:nyprizes:0'),('⏱ Дата и количество','admin:nysettings')],
            [('🧪 Тест итогов','admin:nytest'),('📥 Excel','admin:nyexport')],
            [('Удалить заявку','admin:nyremovehelp'),('История рероллов','admin:nyhist:0')],back])

    @router.callback_query(F.data=='admin:nysettings')
    async def settings_help(c):
        if not await cb_allowed(c):return
        await c.answer()
        await screen(c.message,'<b>Настройки</b>\nОтправьте команду:\n<code>/nycount 32</code> — от 1 до 99 призов.\n<code>/nyend 01.01.2027 00:00</code> — новая дата и время по Магнитогорску (UTC+5).\nСуществующие заявки сохраняются.',[tools_back])

    @router.callback_query(F.data.regexp(r'^admin:nyprizes:\d{1,2}$'))
    async def prizes(c):
        if not await cb_allowed(c):return
        await c.answer()
        s,items=await db.new_year_catalog()
        page=min(int(c.data.rsplit(':',1)[1]),max(0,(len(items)-1)//10))
        lines=['🎁 <b>Призы</b>',f'{page+1}/{(len(items)+9)//10}','']
        for i,p in enumerate(items[page*10:(page+1)*10],page*10+1):
            lines.append(f'{i}. {html.escape(p["title"])}')
        lines.extend(['','<code>/nyname 2 Мишка с подписью</code> — название.','<code>/nyname 2 gifts Название</code> — категория и название (gifts/stars/drinks).','Отправьте фото с подписью <code>/nyphoto 2</code> — заменить картинку.','<code>/nyresetphoto 2</code> — исходное фото.'])
        nav=[]
        if page:nav.append(('←',f'admin:nyprizes:{page-1}'))
        if (page+1)*10<len(items):nav.append(('→',f'admin:nyprizes:{page+1}'))
        await screen(c.message,'\n'.join(lines),([nav] if nav else [])+[tools_back])

    @router.message(Command('nycount','nyend','nyname','nyresetphoto'))
    async def edit(m, command):
        if not await msg_allowed(m):return
        args=(command.args or '').strip()
        try:
            if command.command.lower()=='nycount':
                await db.new_year_set_count(int(args))
            elif command.command.lower()=='nyend':
                await db.new_year_set_deadline(datetime.strptime(args,'%d.%m.%Y %H:%M').replace(tzinfo=LOCAL_TZ))
            elif command.command.lower()=='nyname':
                place, title=args.split(maxsplit=1)
                category=None
                parts=title.split(maxsplit=1)
                if len(parts)==2 and parts[0] in ('stars','drinks','gifts'):
                    category,title=parts
                await db.new_year_set_prize(int(place),title=title,category=category)
            else:
                await db.new_year_set_prize(int(args),reset_image=True)
        except (ValueError,TypeError) as exc:
            await m.answer('Не удалось изменить настройки. '+html.escape(str(exc)),parse_mode='HTML')
            return
        await screen(m,'✅ Сохранено. Сайт получит новые настройки автоматически.',[tools_back])

    @router.message(F.photo, F.caption.regexp(r'^/nyphoto(?:@\w+)?\s+\d{1,2}\s*$'))
    async def photo(m):
        if not await msg_allowed(m):return
        place=int(m.caption.split()[-1])
        try:
            file=m.photo[-1]
            if file.file_size and file.file_size>10*1024*1024:
                raise ValueError('Фото больше 10 МБ.')
            buffer=BytesIO()
            await m.bot.download(file,destination=buffer)
            if buffer.tell()>10*1024*1024:raise ValueError('Фото больше 10 МБ.')
            raw=await asyncio.to_thread(compress_photo,buffer.getvalue())
            await db.new_year_set_prize(place,image=raw)
        except (ValueError,OSError) as exc:
            await m.answer('Не удалось сохранить фото: '+html.escape(str(exc)),parse_mode='HTML')
            return
        await screen(m,f'✅ Изображение приза №{place} обновлено.',[tools_back])

    async def test_screen(c):
        preview=await db.new_year_test_preview()
        if preview:
            expires=parse(preview['expires_at']).astimezone(LOCAL_TZ).strftime('%H:%M:%S')
            lines=['🧪 <b>Тест на сайте включён</b>',
                   f'Тестовых победителей: {len(preview["winners"])}.',
                   f'Автоотключение в {expires} (МГН) или в момент настоящих итогов.',
                   'На сайте показаны вымышленные победители с пометкой «ТЕСТ».',
                   'Настоящие заявки и результаты не изменяются.',
                   '<a href="https://mgnvpn.ru/">Открыть сайт</a>']
            rows=[[('⏹ Выключить тест','admin:nytestoff')],
                  [('Реролл тестового места №1','admin:nytestreroll')],
                  [('Заново выбрать тестовых победителей','admin:nyteston')],tools_back]
        else:
            lines=['🧪 <b>Тест на сайте выключен</b>',
                   'Включите демонстрацию итогов, чтобы увидеть анимацию, карточки и реролл.',
                   'Посетители увидят пометку «ТЕСТ». Реальные данные останутся в сохранности.',
                   'Тест выключается вручную или автоматически через 30 минут.']
            rows=[[('▶ Включить тест на сайте','admin:nyteston')],tools_back]
        await screen(c.message,'\n\n'.join(lines),rows)

    @router.callback_query(F.data=='admin:nytest')
    async def test(c):
        if not await cb_allowed(c):return
        await c.answer()
        await test_screen(c)

    @router.callback_query(F.data.in_({'admin:nyteston','admin:nytestoff','admin:nytestreroll'}))
    async def test_control(c):
        if not await cb_allowed(c):return
        try:
            if c.data=='admin:nyteston':
                await db.new_year_enable_test(c.from_user.id)
                answer='Тест включён'
            elif c.data=='admin:nytestoff':
                await db.new_year_disable_test()
                answer='Тест выключен'
            else:
                await db.new_year_test_reroll(c.from_user.id)
                answer='Тестовое место №1 обновлено'
        except ValueError as exc:
            await c.answer(str(exc),show_alert=True)
            return
        await c.answer(answer)
        await test_screen(c)

    @router.callback_query(F.data=='admin:nyexport')
    async def export(c):
        if not await cb_allowed(c):return
        await c.answer('Готовлю Excel')
        rows=await db.new_year_export_rows()
        result=await asyncio.to_thread(make_xlsx,rows)
        await c.message.answer_document(BufferedInputFile(result,filename='new-year-participants.xlsx'),caption=f'Уникальных заявок: {len(rows)}')

    @router.callback_query(F.data=='admin:nyremovehelp')
    async def remove_help(c):
        if not await cb_allowed(c):return
        await c.answer()
        await screen(c.message,'Чтобы исключить фейковую заявку, отправьте <code>/nyremove @username</code>.\nПотребуется подтверждение. После удаления повторная заявка этого юзернейма будет отклонена. После окончания розыгрыша используйте рероллы.',[tools_back])

    @router.message(Command('nyremove'))
    async def remove(m,command):
        if not await msg_allowed(m):return
        username=(command.args or '').strip().lstrip('@')
        if not re.fullmatch(r'[A-Za-z0-9_]{5,32}',username):
            await m.answer('Укажите корректный юзернейм: /nyremove @username')
            return
        await screen(m,f'Исключить @{html.escape(username)} из розыгрыша как фейковую заявку?',[
            [('Подтвердить удаление',f'admin:nyremove:{username.lower()}')],tools_back])

    @router.callback_query(F.data.regexp(r'^admin:nyremove:[a-z0-9_]{5,32}$'))
    async def remove_confirm(c):
        if not await cb_allowed(c):return
        username=c.data.rsplit(':',1)[1]
        try:
            await db.new_year_remove(username,c.from_user.id)
        except ValueError as exc:
            await c.answer(str(exc),show_alert=True)
            return
        await c.answer('Заявка исключена',show_alert=True)
        await screen(c.message,f'✅ @{html.escape(username)} исключён. Счётчик обновится автоматически.',[tools_back])

    @router.callback_query(F.data.regexp(r'^admin:nyhist:\d{1,8}$'))
    async def history(c):
        if not await cb_allowed(c):return
        await c.answer()
        rows,page,total=await db.new_year_history(int(c.data.rsplit(':',1)[1]))
        lines=['📜 <b>История рероллов</b>',f'Всего: {total}','']
        for r in rows:
            old=html.escape(r['old_key'] or '—')
            new=html.escape(r['new_key'] or 'место свободно')
            date=parse(r['created_at']).astimezone(LOCAL_TZ).strftime('%d.%m.%Y %H:%M')
            reason='Не выполнено условие подписки' if r['reason']=='subscription_failed' else html.escape(r['reason'])
            lines.extend([f'№{r["place"]}: @{old} → {new}',f'{date} · админ {r["actor_id"]} · {reason}',''])
        if not rows:lines.append('Рероллов пока нет.')
        nav=[]
        if page:nav.append(('←',f'admin:nyhist:{page-1}'))
        if (page+1)*8<total:nav.append(('→',f'admin:nyhist:{page+1}'))
        await screen(c.message,'\n'.join(lines),([nav] if nav else [])+[tools_back])
