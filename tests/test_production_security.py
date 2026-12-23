import asyncio
import hashlib
import hmac
import json
import time
from dataclasses import replace
from datetime import timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlencode
from unittest.mock import AsyncMock

import aiosqlite
import pytest
from aiohttp import ClientSession, web

from app import distribute_existing_trials_once, notify_admins_restarted
from config import Config
from db import Database, utcnow, from_iso
from miniapp import MiniAppServer, validate_init_data
from handlers import (
    build_router,
    connection_keyboard,
    device_payment_keyboard,
    gift_plans_keyboard,
    main_keyboard,
    main_menu_inline_keyboard,
    payment_methods_keyboard,
    plans_keyboard,
    format_admin_server_status,
)
from vpn import H1CloudVpnProvider

TOKEN = '123456:TEST_ONLY'


def test_admin_server_status_uses_live_h1_countries_not_old_static_list():
    servers = [
        {"name": "🇳🇱 Нидерланды", "available": True, "latency_ms": 30},
        {"name": "🇵🇰 Пакистан", "available": True, "latency_ms": 33},
        {"name": "🇹🇷 Турция", "available": True, "latency_ms": 56},
        {"name": "🇩🇪 Германия", "available": True, "latency_ms": 72},
        {"name": "🇺🇸 США 1", "available": True, "latency_ms": 163},
        {"name": "🇫🇮 Финляндия", "available": True, "latency_ms": 102},
    ]
    rendered = format_admin_server_status(servers)
    assert rendered == (
        "🖥 <b>Состояние серверов</b>\n"
        "✅ <b>🇳🇱 Нидерланды</b> · 30 мс\n"
        "✅ <b>🇵🇰 Пакистан</b> · 33 мс\n"
        "✅ <b>🇹🇷 Турция</b> · 56 мс\n"
        "✅ <b>🇩🇪 Германия</b> · 72 мс\n"
        "✅ <b>🇺🇸 США 1</b> · 163 мс\n"
        "✅ <b>🇫🇮 Финляндия</b> · 102 мс"
    )
    assert "Польша" not in rendered and "США 2" not in rendered


def test_admin_server_status_distinguishes_unknown_and_escapes_names():
    servers = [
        {"name": "🇩🇪 Германия", "available": None, "latency_ms": None},
        {"name": "🇹🇷 Турция", "available": False, "latency_ms": None},
        {"name": "<script>hi</script>", "available": True, "latency_ms": 30},
    ]
    rendered = format_admin_server_status(servers)
    assert "⚪ <b>🇩🇪 Германия</b>" in rendered
    assert "❌ <b>🇹🇷 Турция</b>" in rendered
    assert "&lt;script&gt;" in rendered and "<script>" not in rendered


def test_admin_server_status_no_false_offline_placeholders():
    assert format_admin_server_status([]) == (
        "🖥 <b>Состояние серверов</b>\n"
        "➖ H1 пока не вернул список серверов"
    )


def test_existing_channel_member_receives_one_trial_and_notification(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)

    async def run():
        config = replace(
            Config.from_env(),
            db_path=str(tmp_path / "existing-trial.db"),
            channel_url="https://t.me/mgnvpnn",
        )
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(701, "member", "Member")
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="member")),
            send_message=AsyncMock(),
        )
        provider = SimpleNamespace(provision=AsyncMock())

        granted, checked, members, notified = await distribute_existing_trials_once(
            bot, db, config, provider
        )
        assert (granted, checked, members, notified) == (1, 1, 1, 1)
        user = await db.get_user(701)
        assert user["trial_used"] == 1
        assert user["plan_name"] == "Пробный доступ"
        assert bot.send_message.await_count == 1
        button = bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
        assert button.callback_data is None
        assert button.web_app.url == config.miniapp_url

        assert await distribute_existing_trials_once(bot, db, config, provider) == (0, 0, 0, 0)

    asyncio.run(run())


def signed(user=None, age=0):
    fields = {'auth_date': str(int(time.time()) - age), 'user': json.dumps(user or {'id': 42, 'first_name': 'Test'})}
    check = '\n'.join(f'{k}={v}' for k, v in sorted(fields.items()))
    secret = hmac.new(b'WebAppData', TOKEN.encode(), hashlib.sha256).digest()
    fields['hash'] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.mark.parametrize('raw', ['', 'hash=bad', signed(age=7200), signed(age=-3600), signed({'id': 'abc'}), signed({'id': -1}), signed({'id': True}), signed()+'&user=bad'])
def test_reject_invalid_auth(raw):
    with pytest.raises(web.HTTPUnauthorized):
        validate_init_data(raw, TOKEN)


def test_canonical_config_and_back(monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://attacker.invalid')
    monkeypatch.setenv('VPN_SUB_BASE_URL', 'https://sub.mgnvpn.ru/sub')
    monkeypatch.delenv('ADMIN_IDS', raising=False)
    config = Config.from_env()
    assert config.miniapp_url == 'https://mgnvpn.ru/app'
    assert config.vpn_sub_base_url == 'https://mgnvpn.ru/sub'
    assert config.admin_ids == ()
    buttons = connection_keyboard('https://mgnvpn.ru/sub/'+'a'*32).inline_keyboard
    assert len(buttons) == 6
    assert buttons[1][0].url == 'https://mgnvpn.ru/client/incy/'+'a'*32
    assert buttons[0][0].url == 'https://mgnvpn.ru/client/happ/'+'a'*32
    assert buttons[2][0].copy_text.text == 'https://mgnvpn.ru/sub/'+'a'*32
    assert buttons[3][0].callback_data == 'plans'
    assert buttons[4][0].callback_data == 'menu:devices'
    assert buttons[5][0].text == '⬅️ Назад'
    assert buttons[5][0].icon_custom_emoji_id is None


def test_main_inline_menu_has_reference_layout_with_colors_and_no_premium_icons():
    markup = main_menu_inline_keyboard(
        "full",
        "https://mgnvpn.ru/app",
        active=True,
    )
    rows = markup.inline_keyboard
    labels = [row[0].text for row in rows]
    assert labels == [
        "📱 Открыть приложение",
        "📊 Моя подписка",
        "🎁 Подарить другу",
        "👥 Пригласить друга",
        "🆘 Поддержка",
        "ℹ️ О сервисе",
        "🛡 Админ-панель",
    ]
    assert rows[0][0].web_app.url == "https://mgnvpn.ru/app"
    assert rows[1][0].callback_data == "menu:connect"
    assert rows[2][0].callback_data == "menu:gift"
    assert rows[2][1].callback_data == "menu:promo"
    assert rows[4][0].callback_data == "menu:support"
    assert all(
        button.icon_custom_emoji_id is None
        for row in rows
        for button in row
    )
    assert rows[0][0].style == "primary"
    assert rows[1][0].style == "success"
    assert all(
        button.style == "primary"
        for row in rows[2:]
        for button in row
    )
    assert all("Баланс" not in button.text for row in rows for button in row)


def test_main_inline_menu_switches_to_purchase_without_subscription():
    markup = main_menu_inline_keyboard(
        None,
        "https://mgnvpn.ru/app",
        active=False,
    )
    rows = markup.inline_keyboard
    assert rows[1][0].text == "💳 Купить подписку"
    assert rows[1][0].callback_data == "plans"
    assert rows[1][0].style == "success"
    assert all("Админ-панель" not in button.text for row in rows for button in row)


def test_main_reply_keyboard_has_only_vpn_and_home():
    keyboard = main_keyboard(EmojiBank(()), custom_icons=False, active=True, admin=True)
    assert [[button.text for button in row] for row in keyboard.keyboard] == [
        ["🌐 VPN", "🏠 Главное меню"]
    ]


def test_atomic_payments_and_concurrency(tmp_path):
    async def run():
        db = Database(str(tmp_path/'test.db'))
        await db.init()
        await db.ensure_user(42, None, 'Test')
        await db.create_sbp_payment('p', 'o', 42, '30', 70)
        results = await asyncio.gather(*(db.settle_sbp_payment('p') for _ in range(8)))
        assert results.count(True) == 1
        until = (await db.get_user(42))['subscription_until']
        assert from_iso(until) > utcnow()+timedelta(days=29)
        await db.set_sbp_status('p', 'processing')
        assert (await db.get_sbp_payment('p'))['status'] == 'paid'
        assert not await Database(db.path).settle_sbp_payment('p')
        assert (await db.get_user(42))['subscription_until'] == until
        with pytest.raises(aiosqlite.IntegrityError):
            await db.create_sbp_payment('p', 'o', 42, '30', 70)
        await db.create_sbp_payment('invalid', 'invalid', 42, 'missing-plan', 1)
        with pytest.raises(ValueError):
            await db.settle_sbp_payment('invalid')
        assert (await db.get_sbp_payment('invalid'))['status'] == 'created'
        await db.create_payment_intent(intent_id='intent', buyer_id=42, target_id=42, product_code='30', original_amount_rub=70, discount_amount_rub=0, final_amount_rub=70, currency='XTR', currency_amount=44)
        assert await db.settle_star_payment('charge', 42, 42, '30', 44, 'intent')
        assert not await db.settle_star_payment('charge', 42, 42, '30', 44, 'intent')
        assert not await db.settle_star_payment('another-charge', 42, 42, '30', 44, 'intent')
        assert (await db.get_payment_intent('intent'))['status'] == 'paid'
        await asyncio.gather(*(db.extend_subscription(42, 1, 'Test', 1) for _ in range(5)))
        assert from_iso((await db.get_user(42))['subscription_until']) >= from_iso(until)+timedelta(days=12)
    asyncio.run(run())


def test_http_security_routes_and_subscription(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)
    async def run():
        config = replace(Config.from_env(), db_path=str(tmp_path/'http.db'), miniapp_host='127.0.0.1', miniapp_port=0)
        db = Database(config.db_path)
        await db.init()
        user = await db.ensure_user(42, None, 'Test')
        provider = SimpleNamespace(mode_name='h1cloud', service_ready=False, capabilities=H1CloudVpnProvider.capabilities,
                                   fetch_subscription=AsyncMock(return_value=(b'vless://test@example.com:443#test', {})))
        server = MiniAppServer(SimpleNamespace(), config, db, provider)
        await server.start()
        port = server.site._server.sockets[0].getsockname()[1]
        async with ClientSession(base_url=f'http://127.0.0.1:{port}') as client:
            root = await client.get('/')
            app = await client.get('/app')
            assert root.status == app.status == 200
            root_html=await root.text()
            assert 'VPN без лишних' in root_html
            assert 'Новогодний розыгрыш' not in root_html
            assert await (await client.get('/vpn')).text() == root_html
            giveaway = await client.get('/giveaway')
            assert giveaway.status == 200
            assert 'Новогодний розыгрыш' in await giveaway.text()
            assert 'hero-copy' in root_html
            assert 'agreement-part' not in root_html
            agreement = await client.get('/agreement', allow_redirects=False)
            privacy = await client.get('/privacy', allow_redirects=False)
            assert agreement.status == privacy.status == 302
            assert agreement.headers['Location'] == 'https://telegra.ph/PUBLICHNAYA-OFERTA-08-12-15'
            assert privacy.headers['Location'] == 'https://telegra.ph/POLITIKA-KONFIDENCIALNOSTI-08-12-99'
            assert all(f'от {price} ₽' in root_html for price in (75,195,360,585))
            assert 'id-payment-form' not in root_html
            assert 'Оплата по ID' not in root_html
            assert 'https://t.me/mgnvpn_bot?startapp' in root_html
            assert 'bottomNav' in await app.text()
            health_response = await client.get('/api/miniapp/health')
            assert health_response.status == 200
            health_payload = await health_response.json()
            assert health_payload["ok"] is True
            assert health_payload["readiness_url"] == "/api/miniapp/ready"
            ready_response = await client.get('/api/miniapp/ready')
            assert ready_response.status == 503

            catalog_response = await client.get('/api/public/catalog')
            assert catalog_response.status == 200
            catalog = await catalog_response.json()
            prices = {item['code']: item['price_rub'] for item in catalog['plans']}
            assert prices == {'30': 70, '90': 170, '180': 370, '365': 777}
            popular = [item['code'] for item in catalog['plans'] if item.get('popular')]
            assert popular == ['90']
            savings = {item['code']: item['savings_rub'] for item in catalog['plans']}
            assert savings['90'] == 40 and savings['180'] == 50 and savings['365'] == 63
            assert catalog['max_devices'] == 5
            assert (await client.get('/api/miniapp/me')).status == 401
            await db.create_service_promo(
                code='MGN20', promo_type='discount', value=20,
                created_by=1, applicable_plans='90',
            )
            discount_response = await client.post(
                '/api/miniapp/promo/redeem',
                json={'code':'mgn20'},
                headers={'X-Telegram-Init-Data': signed()},
            )
            assert discount_response.status == 200
            assert await discount_response.json() == {
                'ok': True, 'type': 'discount', 'code': 'MGN20', 'value': 20,
            }
            for data in ('[]', 'null', '{', '{"code":12}', '{"code":"'+'x'*65+'"}'):
                response = await client.post('/api/miniapp/promo/redeem', data=data, headers={'X-Telegram-Init-Data': signed()})
                assert response.status == 400
                assert 'message' in await response.json()
                assert 'no-store' in response.headers['Cache-Control']
            oversized = await client.post('/api/miniapp/payment/stars', data='x'*70000, headers={'X-Telegram-Init-Data': signed()})
            assert oversized.status == 413
            token = user['sub_token']
            assert (await client.get('/sub/not-a-token')).status == 404
            assert (await client.get('/sub/'+token)).status == 403
            await db.extend_subscription(42, 7, 'Test', 1)
            server._schedule_subscription_federation_refresh = lambda *args: None
            response = await client.get('/sub/'+token)
            assert response.status == 200
            assert 'no-store' in response.headers['Cache-Control']
            redirect = await client.get('/client/happ/'+token)
            assert redirect.status == 200
            assert 'happ://add/https://mgnvpn.ru/sub/' in await redirect.text()
            assert 'nonce-' in redirect.headers['Content-Security-Policy']
            assert redirect.headers['Referrer-Policy'] == 'no-referrer'
            assert server._external_base_url(None) == 'https://mgnvpn.ru'
            await db.revoke_subscription(42)
            assert (await client.get('/sub/'+token)).status == 403
        await server.close()
    asyncio.run(run())
import logging
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from app import SecretSafeFormatter
from emoji import EmojiBank, EmojiFallbackMiddleware
from payments import get_payment, create_payment, RollyPayError


def test_admin_callbacks_reject_regular_user(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)
    async def run():
        config = replace(Config.from_env(), admin_ids=(1,), db_path=str(tmp_path/'admin.db'))
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(42, None, 'User')
        router = build_router(config, db, EmojiBank(()), SimpleNamespace())
        checked = []
        for handler in router.callback_query.handlers:
            if handler.callback.__name__.startswith('admin_') or handler.callback.__name__ == 'support_reply':
                callback = SimpleNamespace(from_user=SimpleNamespace(id=42), answer=AsyncMock(), message=None, data='admin:grant:42:365')
                await handler.callback(callback)
                checked.append(handler.callback.__name__)
        assert len(checked) >= 5
        assert (await db.get_user(42))['subscription_until'] is None
    asyncio.run(run())


def test_admin_can_reply_to_support_ticket_and_user_is_notified(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(Config.from_env(), admin_ids=(1,), db_path=str(tmp_path/'support-reply.db'))
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(1, 'admin', 'Admin')
        await db.ensure_user(42, 'client', 'Client')
        ticket = await db.create_support_thread(
            telegram_id=42,
            username='client',
            first_name='Client',
            message_type='text',
            text='VPN не подключается',
        )
        ticket_id = int(ticket['id'])
        router = build_router(config, db, EmojiBank(()), SimpleNamespace())
        reply_start = next(
            item.callback for item in router.callback_query.handlers
            if item.callback.__name__ == 'support_reply_start'
        )
        text_router = next(
            item.callback for item in router.message.handlers
            if item.callback.__name__ == 'support_text_router'
        )

        prompt = SimpleNamespace(answer=AsyncMock())
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=1, username='admin', first_name='Admin'),
            answer=AsyncMock(),
            message=prompt,
            data=f'support:reply:{ticket_id}',
        )
        await reply_start(callback)
        assert (await db.get_support_session(1))['mode'] == 'admin_reply'

        bot = SimpleNamespace(send_message=AsyncMock())
        message = SimpleNamespace(
            from_user=callback.from_user,
            text='Перезапустите приложение — исправление уже установлено.',
            photo=None,
            video=None,
            bot=bot,
            answer=AsyncMock(),
        )
        await text_router(message)

        messages = await db.list_support_messages(ticket_id, is_admin=True)
        assert len(messages) == 2
        assert messages[-1]['sender_type'] == 'admin'
        assert messages[-1]['text'] == message.text
        assert await db.get_support_session(1) is None
        assert bot.send_message.await_args.kwargs['chat_id'] == 42
        assert 'Ответ поддержки' in bot.send_message.await_args.kwargs['text']

    asyncio.run(run())


def test_miniapp_render_has_no_out_of_scope_page_reference():
    source = (__import__('pathlib').Path(__file__).parents[1] / 'miniapp' / 'web' / 'app.js').read_text(encoding='utf-8')
    render_block = source.split('function render(){', 1)[1].split('function go(page){', 1)[0]
    go_block = source.split('function go(page){', 1)[1].split('async function load(', 1)[0]
    assert "if(page==='support')" not in render_block
    assert "if(page==='support')loadSupport();" in go_block


def test_miniapp_state_failure_provisions_in_background(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(Config.from_env(), db_path=str(tmp_path/'fast-start.db'))
        db = Database(config.db_path)
        await db.init()
        user = await db.ensure_user(42, None, 'Test')
        user = await db.extend_subscription(42, 7, 'Test', 1)
        blocker = asyncio.Event()

        async def provision(_user):
            await blocker.wait()

        provider = SimpleNamespace(
            mode_name='h1cloud', service_ready=True,
            get_state=AsyncMock(side_effect=RuntimeError('offline')),
            provision=AsyncMock(side_effect=provision),
        )
        server = MiniAppServer(SimpleNamespace(), config, db, provider)
        state, ok = await server._load_state(user)
        assert not ok
        assert state.devices == []
        assert 42 in server._reconcile_tasks
        await server.close()

    asyncio.run(run())


def test_admin_users_screen_fits_telegram_caption_and_search_does_not_collide(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(Config.from_env(), admin_ids=(1,), db_path=str(tmp_path/'users.db'))
        db = Database(config.db_path)
        await db.init()
        for user_id in range(1, 16):
            await db.ensure_user(user_id, f'user_{user_id}', 'Очень длинное имя пользователя')
        bot = SimpleNamespace(send_photo=AsyncMock(return_value=SimpleNamespace(message_id=77)))
        message = SimpleNamespace(bot=bot, chat=SimpleNamespace(id=1))
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=1, username='owner', first_name='Owner'),
            answer=AsyncMock(), message=message, data='admin:users',
        )
        router = build_router(config, db, EmojiBank(()), SimpleNamespace())
        users_handler = next(item for item in router.callback_query.handlers if item.callback.__name__ == 'admin_users_callback')
        search_handler = next(item for item in router.callback_query.handlers if item.callback.__name__ == 'admin_user_search')
        assert (await users_handler.check(SimpleNamespace(data='admin:users')))[0]
        assert (await users_handler.check(SimpleNamespace(data='admin:users:2')))[0]
        assert not (await users_handler.check(SimpleNamespace(data='admin:usersearch')))[0]
        assert (await search_handler.check(SimpleNamespace(data='admin:usersearch')))[0]
        await users_handler.callback(callback)
        caption = bot.send_photo.await_args.kwargs['caption']
        assert len(caption) <= 1000
        assert 'Пользователи' in caption
        markup = bot.send_photo.await_args.kwargs['reply_markup']
        user_buttons = [
            button
            for row in markup.inline_keyboard
            for button in row
            if str(button.callback_data or '').startswith('admin:user:')
        ]
        assert any('user_1' in button.text for button in user_buttons)
        assert all(button.icon_custom_emoji_id is None for button in user_buttons)
        assert all(button.style == 'danger' for button in user_buttons)

    asyncio.run(run())


def test_admin_grant_notifies_recipient_with_devices_and_connect_button(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(Config.from_env(), admin_ids=(1,), db_path=str(tmp_path/'grant.db'))
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(1, 'owner', 'Owner')
        await db.ensure_user(42, 'recipient', 'Recipient')
        bot = SimpleNamespace(
            send_message=AsyncMock(),
            send_photo=AsyncMock(return_value=SimpleNamespace(message_id=88)),
        )
        message = SimpleNamespace(bot=bot, chat=SimpleNamespace(id=1))
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=1, username='owner', first_name='Owner'),
            answer=AsyncMock(), message=message, data='admin:grant:42:30',
        )
        provider = SimpleNamespace(service_ready=False, provision=AsyncMock())
        router = build_router(config, db, EmojiBank(()), provider)
        handler = next(item for item in router.callback_query.handlers if item.callback.__name__ == 'admin_grant_callback')
        await handler.callback(callback)
        notice = bot.send_message.await_args.kwargs
        assert notice['chat_id'] == 42
        assert 'на 30 дней' in notice['text']
        assert 'до 2' in notice['text']
        assert notice['reply_markup'].inline_keyboard[0][0].callback_data == 'menu:connect'

    asyncio.run(run())


def test_reply_keyboard_navigation_replaces_screen_and_removes_button_message(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(Config.from_env(), db_path=str(tmp_path/'reply-navigation.db'))
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(42, 'user', 'User')
        await db.set_last_menu_message(42, 77)
        bot = SimpleNamespace(
            delete_message=AsyncMock(),
            send_photo=AsyncMock(return_value=SimpleNamespace(message_id=88)),
        )
        actor = SimpleNamespace(id=42, username='user', first_name='User')
        message = SimpleNamespace(
            from_user=actor,
            bot=bot,
            chat=SimpleNamespace(id=42),
            message_id=55,
            text='Профиль',
        )
        router = build_router(config, db, EmojiBank(()), SimpleNamespace(service_ready=False))
        handler = next(item for item in router.message.handlers if item.callback.__name__ == 'profile')
        await handler.callback(message)
        deleted_ids = [call.kwargs['message_id'] for call in bot.delete_message.await_args_list]
        assert deleted_ids == [55, 77]
        assert bot.send_photo.await_count == 1
        sent_markup = bot.send_photo.await_args.kwargs['reply_markup']
        # A bottom ReplyKeyboard tap may recreate the tracked photo message,
        # but it must keep the destination screen's inline controls.
        assert sent_markup.inline_keyboard[0][0].text == '💳 Купить VPN'
        assert sent_markup.inline_keyboard[0][0].callback_data == 'plans'
        assert sent_markup.inline_keyboard[-1][0].text == '⬅️ Назад'
        assert sent_markup.inline_keyboard[-1][0].callback_data == 'home'
        assert (await db.get_user(42))['last_menu_message_id'] == 88

    asyncio.run(run())


def test_inline_navigation_sends_fresh_screen_and_reuses_saved_banner_file_id(tmp_path, monkeypatch):
    monkeypatch.setenv('BOT_TOKEN', TOKEN)

    async def run():
        config = replace(
            Config.from_env(),
            db_path=str(tmp_path/'fresh-navigation.db'),
            main_menu_banner_file_id='',
        )
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(42, 'user', 'User')
        await db.set_last_menu_message(42, 77)
        sent_photo = SimpleNamespace(
            message_id=88,
            photo=[SimpleNamespace(file_id='telegram-banner-file-id')],
        )
        bot = SimpleNamespace(
            delete_message=AsyncMock(),
            send_photo=AsyncMock(return_value=sent_photo),
        )
        actor = SimpleNamespace(id=42, username='user', first_name='User')
        message = SimpleNamespace(bot=bot, chat=SimpleNamespace(id=42))
        callback = SimpleNamespace(
            from_user=actor,
            message=message,
            data='menu:profile',
            answer=AsyncMock(),
        )
        router = build_router(config, db, EmojiBank(()), SimpleNamespace(service_ready=False))
        handler = next(
            item.callback for item in router.callback_query.handlers
            if item.callback.__name__ == 'menu_profile'
        )

        await handler(callback)
        bot.delete_message.assert_awaited_once_with(chat_id=42, message_id=77)
        assert bot.send_photo.await_count == 1
        assert (tmp_path/'main_menu_banner_file_id.txt').read_text(encoding='utf-8') == 'telegram-banner-file-id'
        assert (await db.get_user(42))['last_menu_message_id'] == 88

        await handler(callback)
        assert bot.send_photo.await_count == 2
        assert bot.send_photo.await_args.kwargs['photo'] == 'telegram-banner-file-id'
        assert bot.delete_message.await_args.kwargs['message_id'] == 88

    asyncio.run(run())


@pytest.mark.parametrize("source", ["anonchat_mgn", "pozor_mgn", "utm_telegram_ads"])
def test_campaign_start_records_source_once(tmp_path, monkeypatch, source):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)

    async def run():
        config = replace(
            Config.from_env(),
            db_path=str(tmp_path / f"start-{source}.db"),
            main_menu_banner_file_id="",
        )
        db = Database(config.db_path)
        await db.init()
        bot = SimpleNamespace(
            send_chat_action=AsyncMock(),
            delete_message=AsyncMock(),
            send_message=AsyncMock(
                return_value=SimpleNamespace(message_id=88, delete=AsyncMock())
            ),
            send_photo=AsyncMock(
                return_value=SimpleNamespace(message_id=89)
            ),
        )
        actor = SimpleNamespace(
            id=42,
            username="anon",
            first_name="Anon",
        )
        message = SimpleNamespace(
            from_user=actor,
            bot=bot,
            chat=SimpleNamespace(id=42),
            message_id=1,
            answer=AsyncMock(
                return_value=SimpleNamespace(delete=AsyncMock())
            ),
        )
        router = build_router(
            config,
            db,
            EmojiBank(()),
            SimpleNamespace(service_ready=False),
        )
        handler = next(
            item.callback
            for item in router.message.handlers
            if item.callback.__name__ == "start"
        )

        await handler(
            message,
            SimpleNamespace(args=source),
        )
        user = await db.get_user(42)
        assert user["attribution_source"] == source

        await db.set_attribution_source_once(42, "another")
        user = await db.get_user(42)
        assert user["attribution_source"] == source

    asyncio.run(run())


def test_new_user_must_join_channel_before_home_opens(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)

    async def run():
        config = replace(
            Config.from_env(),
            db_path=str(tmp_path / "channel-gate.db"),
            channel_url="https://t.me/mgnvpnn",
            main_menu_banner_file_id="",
        )
        db = Database(config.db_path)
        await db.init()
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="left")),
            send_chat_action=AsyncMock(),
            delete_message=AsyncMock(),
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=88)),
            send_photo=AsyncMock(return_value=SimpleNamespace(message_id=89)),
        )
        actor = SimpleNamespace(id=77, username="new", first_name="New")
        message = SimpleNamespace(
            from_user=actor,
            bot=bot,
            chat=SimpleNamespace(id=77),
            message_id=1,
            answer=AsyncMock(return_value=SimpleNamespace(delete=AsyncMock())),
        )
        router = build_router(config, db, EmojiBank(()), SimpleNamespace(service_ready=False))
        start_handler = next(
            item.callback for item in router.message.handlers
            if item.callback.__name__ == "start"
        )
        await start_handler(message, SimpleNamespace(args=None))
        assert (await db.get_user(77))["channel_verified_at"] is None
        gate_markup = message.answer.await_args.kwargs["reply_markup"]
        assert gate_markup.inline_keyboard[0][0].url == "https://t.me/mgnvpnn"
        assert gate_markup.inline_keyboard[1][0].callback_data == "membership:check"
        bot.send_photo.assert_not_awaited()

        bot.get_chat_member.return_value = SimpleNamespace(status="member")
        check_handler = next(
            item.callback for item in router.callback_query.handlers
            if item.callback.__name__ == "membership_check"
        )
        callback = SimpleNamespace(
            from_user=actor,
            bot=bot,
            message=message,
            answer=AsyncMock(),
        )
        await check_handler(callback)
        assert (await db.get_user(77))["channel_verified_at"] is not None
        bot.send_photo.assert_awaited_once()

    asyncio.run(run())


def test_admin_device_update_ignores_expired_callback_query(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)

    async def run():
        config = replace(Config.from_env(), admin_ids=(1,), db_path=str(tmp_path / "expired-callback.db"))
        db = Database(config.db_path)
        await db.init()
        await db.ensure_user(42, "user", "User")

        provider = SimpleNamespace(provision=AsyncMock())
        router = build_router(config, db, EmojiBank(()), provider)
        handler = next(
            item.callback
            for item in router.callback_query.handlers
            if item.callback.__name__ == "admin_set_device"
        )

        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            data="admin:setdevice:42:2",
            message=None,
            answer=AsyncMock(
                side_effect=TelegramBadRequest(
                    method=SendMessage(chat_id=1, text="x"),
                    message="query is too old and response timeout expired or query ID is invalid",
                )
            ),
        )

        await handler(callback)
        assert (await db.get_user(42))["max_devices"] == 2

    asyncio.run(run())


def test_restart_notice_is_sent_once_to_all_admins():
    async def run():
        bot = SimpleNamespace(send_message=AsyncMock())
        db = SimpleNamespace(
            list_admin_roles=AsyncMock(
                return_value=[
                    {"telegram_id": 2, "role": "full"},
                    {"telegram_id": 3, "role": "limited"},
                ]
            )
        )
        config = SimpleNamespace(
            admin_ids=(1, 2),
            display_tz=timezone.utc,
        )
        provider = SimpleNamespace(
            service_ready=True,
            health=AsyncMock(return_value={"ok": True}),
        )

        await notify_admins_restarted(bot, config, db, provider)

        recipients = [
            call.kwargs["chat_id"]
            for call in bot.send_message.await_args_list
        ]
        assert recipients == [1, 2, 3]
        assert all(
            "MGN VPN перезапущен" in call.kwargs["text"]
            and "Бот:</b> запущен" in call.kwargs["text"]
            and "Mini App:</b> запущен" in call.kwargs["text"]
            for call in bot.send_message.await_args_list
        )

    asyncio.run(run())


def test_secret_logging_redacts_urls_and_values():
    formatter = SecretSafeFormatter(SimpleNamespace(bot_token='private-value', h1_api_token='secret-provider'))
    record = logging.LogRecord('test', logging.WARNING, '', 1, 'private-value secret-provider https://mgnvpn.ru/sub/private-token /client/happ/another-token', (), None)
    text = formatter.format(record)
    assert all(value not in text for value in ('private-value', 'secret-provider', 'private-token', 'another-token'))


def test_emoji_fallback_retries_once():
    async def run():
        method = SendMessage(chat_id=42, text='<tg-emoji emoji-id="123">x</tg-emoji>', reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Test', callback_data='home', icon_custom_emoji_id='123')]]))
        request = AsyncMock(side_effect=[TelegramBadRequest(method=method, message='CUSTOM_EMOJI_INVALID'), 'ok'])
        assert await EmojiFallbackMiddleware()(request, None, method) == 'ok'
        fallback = request.call_args.args[1]
        assert fallback.text == 'x'
        assert fallback.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id is None
    asyncio.run(run())


@pytest.mark.parametrize('kind', ['timeout', 'list', 'bad_json', 'http_error', 'unsafe_link'])
def test_payment_provider_errors_are_safe(kind, monkeypatch):
    def respond(request):
        if kind == 'timeout':
            raise httpx.ConnectTimeout('contains-secret-url', request=request)
        if kind == 'list':
            return httpx.Response(200, json=[])
        if kind == 'bad_json':
            return httpx.Response(200, text='not-json')
        if kind == 'http_error':
            return httpx.Response(500, text='contains-secret')
        return httpx.Response(200, json={'payment_id':'p','pay_url':'javascript:alert(1)'})
    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: factory(transport=httpx.MockTransport(respond), **kw))
    config = SimpleNamespace(rollypay_enabled=True, rollypay_api_base='https://payments.invalid', rollypay_api_key='test', rollypay_test_mode=False, rollypay_terminal_id='')
    async def run():
        with pytest.raises(RollyPayError) as error:
            await create_payment(config,'order',Decimal(59),'Test',42)
        assert 'contains-secret' not in str(error.value)
    asyncio.run(run())

@pytest.mark.parametrize('override', [{'amount':'1'}, {'currency':'USD'}, {'order_id':'other'}, {'payment_id':'other'}, {'amount':'sNaN'}])
def test_sbp_rejects_provider_mismatch(tmp_path, monkeypatch, override):
    from aiohttp.test_utils import make_mocked_request
    import miniapp
    monkeypatch.setenv('BOT_TOKEN', TOKEN)
    async def run():
        db = Database(str(tmp_path/'payment.db')); await db.init()
        await db.ensure_user(42,None,'Test')
        await db.create_sbp_payment('p','o',42,'30',70)
        server = MiniAppServer(None, replace(Config.from_env(),db_path=db.path),db,SimpleNamespace(service_ready=False))
        server._auth=AsyncMock(return_value=(42,{},{}))
        remote={'payment_id':'p','order_id':'o','currency':'RUB','amount':'70','status':'paid',**override}
        monkeypatch.setattr(miniapp,'get_payment',AsyncMock(return_value=remote))
        with pytest.raises(web.HTTPConflict):
            await server.sbp_check(make_mocked_request('GET','/',match_info={'payment_id':'p'}))
        assert (await db.get_user(42))['subscription_until'] is None
        assert (await db.get_sbp_payment('p'))['status']=='created'
    asyncio.run(run())


def test_support_validation_and_device_payment_limits(tmp_path):
    async def run():
        db=Database(str(tmp_path/'limits.db')); await db.init()
        await db.ensure_user(42,None,'Test')
        for message in ['', 'x'*3001]:
            with pytest.raises(ValueError):
                await db.create_support_ticket(telegram_id=42,username=None,first_name='Test',message=message)
        ticket=await db.create_support_ticket(telegram_id=42,username=None,first_name='Test',message='x'*3000)
        assert len(ticket['message'])==3000
        for i in range(3):
            assert await db.settle_star_payment('device-'+str(i),42,42,'device',32)
        assert (await db.get_user(42))['max_devices']==5
        with pytest.raises(ValueError):
            await db.settle_star_payment('device-excess',42,42,'device',32)
        assert (await db.get_user(42))['max_devices']==5
    asyncio.run(run())


def test_forwarded_client_ip_is_used_only_for_trusted_proxy():
    server = object.__new__(MiniAppServer)
    server.config = SimpleNamespace(trusted_proxy_ips=("10.0.0.10",))
    trusted = SimpleNamespace(
        remote="10.0.0.10", headers={"X-Forwarded-For": "203.0.113.7, 10.0.0.10"}
    )
    untrusted = SimpleNamespace(
        remote="198.51.100.9", headers={"X-Forwarded-For": "203.0.113.8"}
    )
    malformed = SimpleNamespace(
        remote="10.0.0.10", headers={"X-Forwarded-For": "not-an-ip"}
    )
    assert server._client_identity(trusted) == "203.0.113.7"
    assert server._client_identity(untrusted) == "198.51.100.9"
    assert server._client_identity(malformed) == "10.0.0.10"


def test_admin_buttons_never_use_premium_custom_emoji(monkeypatch):
    import handlers

    class FakeBank:
        def raw_id(self, *_args, **_kwargs):
            return "123456789"

    old_bank = handlers._button_emoji_bank
    handlers._button_emoji_bank = FakeBank()
    try:
        button = handlers.blue_inline_button(
            "👥 Пользователи",
            callback_data="admin:users",
            icon_index=1,
            style="primary",
        )
        assert button.icon_custom_emoji_id is None
        assert button.style == "primary"

        normal = handlers.blue_inline_button(
            "Поддержка",
            callback_data="menu:support",
            icon_index=1,
        )
        assert normal.icon_custom_emoji_id is None
    finally:
        handlers._button_emoji_bank = old_bank


def test_admin_user_status_buttons_support_native_styles():
    import handlers

    active = handlers.admin_inline_button(
        "🟢 @active · до 10.10",
        callback_data="admin:user:1",
        style="success",
    )
    inactive = handlers.admin_inline_button(
        "🔴 @inactive",
        callback_data="admin:user:2",
        style="danger",
    )

    assert active.style == "success"
    assert inactive.style == "danger"
    assert active.icon_custom_emoji_id is None
    assert inactive.icon_custom_emoji_id is None


def test_public_buttons_default_to_plain_emoji_only():
    import handlers

    inline = handlers.blue_inline_button(
        "🆘 Поддержка",
        callback_data="menu:support",
    )
    copied = handlers.copy_inline_button(
        "📋 Скопировать",
        "https://mgnvpn.ru/sub/test",
    )
    reply = handlers.main_keyboard()

    assert inline.icon_custom_emoji_id is None
    assert inline.style == 'primary'
    assert copied.icon_custom_emoji_id is None
    assert all(
        button.icon_custom_emoji_id is None
        for row in reply.keyboard
        for button in row
    )
    assert all(
        button.style == "primary"
        for row in reply.keyboard
        for button in row
    )


def test_main_menu_matches_reference_row_layout():
    markup = main_menu_inline_keyboard(
        "full",
        "https://mgnvpn.ru/app",
        active=True,
    )
    assert [len(row) for row in markup.inline_keyboard] == [1, 1, 2, 1, 1, 1, 1]
    assert markup.inline_keyboard[2][0].text.startswith("🎁")
    assert markup.inline_keyboard[2][1].text.startswith("🎟")


def test_user_section_buttons_are_colored_and_have_regular_emoji(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)
    config = Config.from_env()

    markups = [
        connection_keyboard("https://mgnvpn.ru/sub/" + "a" * 32),
        plans_keyboard(config),
        gift_plans_keyboard(config),
        device_payment_keyboard(),
        payment_methods_keyboard(config, "30"),
    ]

    for markup in markups:
        for row in markup.inline_keyboard:
            for button in row:
                assert button.icon_custom_emoji_id is None
                assert button.style in {"primary", "success", "danger"}
                assert button.text
                assert button.text[0] and not button.text[0].isalnum()


def test_smart_notifications_use_safe_keys_and_cover_abandoned_stars(tmp_path):
    async def run():
        db = Database(str(tmp_path / "smart-notifications.db"))
        await db.init()
        await db.ensure_user(7001, "smart_user", "Smart")
        now = utcnow()
        async with aiosqlite.connect(db.path, timeout=15.0) as conn:
            await conn.execute(
                "UPDATE users SET plan_name=?, subscription_until=? WHERE telegram_id=?",
                ("1 месяц", (now - timedelta(minutes=5)).isoformat(), 7001),
            )
            await conn.commit()
        await db.create_payment_intent(
            intent_id="stars-abandoned-1",
            buyer_id=7001,
            target_id=7001,
            product_code="30",
            original_amount_rub=70,
            discount_amount_rub=0,
            final_amount_rub=70,
            currency="XTR",
            currency_amount=44,
        )
        async with aiosqlite.connect(db.path, timeout=15.0) as conn:
            created = (now - timedelta(minutes=25)).isoformat()
            await conn.execute(
                "UPDATE payment_intents SET status='expired', created_at=?, expires_at=? WHERE intent_id=?",
                (created, (now - timedelta(minutes=5)).isoformat(), "stars-abandoned-1"),
            )
            await conn.commit()

        candidates = await db.smart_notification_candidates(limit=50)
        selected = [item for item in candidates if int(item.get("telegram_id") or 0) == 7001]
        assert {item["kind"] for item in selected} >= {"expired", "abandoned_payment"}
        for item in selected:
            assert all(ch.islower() or ch.isdigit() or ch in ":_-" for ch in item["event_key"])
            assert await db.claim_smart_notification(
                item["event_key"], 7001, item["kind"]
            ) is True
            assert await db.claim_smart_notification(
                item["event_key"], 7001, item["kind"]
            ) is False

    asyncio.run(run())


def test_vpn_identity_rotation_changes_both_ids_and_supports_rollback(tmp_path):
    async def run():
        db = Database(str(tmp_path / "identity-rotation.db"))
        await db.init()
        before = await db.ensure_user(7002, "rotate_user", "Rotate")
        rotated = await db.rotate_vpn_identity(7002)
        assert rotated["sub_token"] != before["sub_token"]
        assert rotated["vpn_client_id"] != before["vpn_client_id"]

        restored = await db.restore_vpn_identity(
            7002,
            sub_token=before["sub_token"],
            vpn_client_id=before["vpn_client_id"],
        )
        assert restored["sub_token"] == before["sub_token"]
        assert restored["vpn_client_id"] == before["vpn_client_id"]

    asyncio.run(run())


def test_device_history_marks_new_country_as_suspicious(tmp_path):
    async def run():
        db = Database(str(tmp_path / "device-history.db"))
        await db.init()
        await db.ensure_user(7003, "device_user", "Device")
        await db.record_device_snapshot(
            7003,
            [{"id": "phone-1", "name": "iPhone", "platform": "iOS", "ip": "1.1.1.1", "country": "LV"}],
        )
        await db.record_device_snapshot(
            7003,
            [{"id": "pc-2", "name": "PC", "platform": "Windows", "ip": "2.2.2.2", "country": "DE"}],
        )
        history = await db.list_device_history(7003)
        german = next(item for item in history if item["device_id"] == "pc-2")
        assert german["suspicious"] == 1
        candidates = await db.smart_notification_candidates(limit=50)
        warning = next(item for item in candidates if item["kind"] == "suspicious_device" and item["telegram_id"] == 7003)
        assert await db.claim_smart_notification(warning["event_key"], 7003, warning["kind"])

    asyncio.run(run())
