"""
MAX Cloner — Telegram Bot Interface (aiogram 3.x)
Управление зеркалированием чатов MAX Messenger через Telegram-бота.
"""

import asyncio
import logging
import os
import threading
from math import ceil

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup

from core.config_manager import load_config, save_config
from core.chat_fetcher import get_chats_list
from core.cloner import ClonerCore

# ─────────────────────────────────────────────────────────────
#  Конфигурация
# ─────────────────────────────────────────────────────────────

BOT_TOKEN = "8775177348:AAGY3Bi7S-IMLyVdyODOxL55fM6qNSDwvXA"
ADMIN_ID = 6621458292

CHATS_PER_PAGE = 6

# ─────────────────────────────────────────────────────────────
#  Логгирование
# ─────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
#  Инициализация бота
# ─────────────────────────────────────────────────────────────

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
router = Router()
dp.include_router(router)

# ─────────────────────────────────────────────────────────────
#  Глобальное состояние клонатора
# ─────────────────────────────────────────────────────────────

cloner_core: ClonerCore | None = None
cloner_thread: threading.Thread | None = None

# Буфер логов: последние N строк + ID сообщения для редактирования
MAX_LOG_LINES = 20
_log_lines: list[str] = []
_log_message_id: int | None = None
_log_lock = threading.Lock()


# ─────────────────────────────────────────────────────────────
#  FSM States
# ─────────────────────────────────────────────────────────────

class AddAccountFSM(StatesGroup):
    waiting_phone = State()
    waiting_token = State()


# ─────────────────────────────────────────────────────────────
#  Вспомогательные функции
# ─────────────────────────────────────────────────────────────

def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


async def send_log(text: str):
    """
    Добавляет строку в буфер логов и обновляет единственное
    сообщение в Telegram редактированием (последние 20 строк).
    """
    global _log_message_id
    if ADMIN_ID == 0:
        return

    with _log_lock:
        _log_lines.append(text)
        # Оставляем только последние MAX_LOG_LINES
        while len(_log_lines) > MAX_LOG_LINES:
            _log_lines.pop(0)
        snapshot = list(_log_lines)

    body = "\n".join(_escape_html(line) for line in snapshot)
    # Telegram ограничивает длину сообщения — обрезаем если нужно
    if len(body) > 3800:
        body = body[-3800:]

    html = f"<b>Логи:</b>\n<blockquote>{body}</blockquote>"

    try:
        if _log_message_id:
            await bot.edit_message_text(
                text=html,
                chat_id=ADMIN_ID,
                message_id=_log_message_id,
            )
        else:
            msg = await bot.send_message(ADMIN_ID, html)
            _log_message_id = msg.message_id
    except Exception as e:
        # Если сообщение удалено или иная ошибка — создаём новое
        if "message to edit not found" in str(e).lower() or "message is not modified" in str(e).lower():
            pass
        else:
            try:
                msg = await bot.send_message(ADMIN_ID, html)
                _log_message_id = msg.message_id
            except Exception:
                logger.warning(f"Не удалось отправить лог админу: {e}")


def _escape_html(text: str) -> str:
    """Экранирует HTML-спецсимволы для безопасной вставки в <code>."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _main_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Аккаунты", callback_data="menu_accounts")],
        [InlineKeyboardButton(text="Настройка групп", callback_data="menu_groups")],
        [InlineKeyboardButton(text="Запуск / Остановка", callback_data="menu_control")],
    ])


def _back_button(target: str = "menu_main") -> InlineKeyboardButton:
    return InlineKeyboardButton(text="« Назад", callback_data=target)


# ─────────────────────────────────────────────────────────────
#  /start
# ─────────────────────────────────────────────────────────────

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("Доступ запрещён.")
        return
    await state.clear()
    await message.answer(
        "<b>MAX Cloner</b>\n"
        "Панель управления зеркалированием чатов.",
        reply_markup=_main_menu_kb(),
    )


@router.callback_query(F.data == "menu_main")
async def cb_main_menu(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    await state.clear()
    await call.message.edit_text(
        "<b>MAX Cloner</b>\n"
        "Панель управления зеркалированием чатов.",
        reply_markup=_main_menu_kb(),
    )
    await call.answer()


# ═════════════════════════════════════════════════════════════
#  1. УПРАВЛЕНИЕ АККАУНТАМИ
# ═════════════════════════════════════════════════════════════

@router.callback_query(F.data == "menu_accounts")
async def cb_accounts_menu(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return

    cfg = load_config()
    accounts = cfg.get("accounts", [])

    lines = ["<b>Аккаунты</b>\n"]
    buttons: list[list[InlineKeyboardButton]] = []

    if not accounts:
        lines.append("<i>Список пуст.</i>")
    else:
        for i, acc in enumerate(accounts):
            phone = acc.get("phone", "—")
            has_token = "да" if acc.get("token") else "нет"
            lines.append(f"{i + 1}. <code>{phone}</code>  (токен: {has_token})")
            buttons.append([
                InlineKeyboardButton(
                    text=f"Удалить {phone}",
                    callback_data=f"acc_del:{i}",
                )
            ])

    buttons.append([InlineKeyboardButton(text="+ Добавить аккаунт", callback_data="acc_add")])
    buttons.append([_back_button()])

    await call.message.edit_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )
    await call.answer()


# ── Удаление аккаунта ────────────────────────────────────────

@router.callback_query(F.data.startswith("acc_del:"))
async def cb_acc_delete(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return

    idx = int(call.data.split(":")[1])
    cfg = load_config()
    accounts = cfg.get("accounts", [])

    if 0 <= idx < len(accounts):
        removed = accounts.pop(idx)
        save_config(cfg)
        await call.answer(f"Удалён: {removed.get('phone', '?')}", show_alert=True)
    else:
        await call.answer("Не найден.", show_alert=True)

    # Обновляем список
    await cb_accounts_menu(call)


# ── Добавление аккаунта (FSM) ───────────────────────────────

@router.callback_query(F.data == "acc_add")
async def cb_acc_add_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return

    await state.set_state(AddAccountFSM.waiting_phone)
    await call.message.edit_text(
        "<b>Добавление аккаунта</b>\n\n"
        "Отправьте <b>номер телефона</b> (например, <code>+79001234567</code>).\n\n"
        "Для отмены — /start",
    )
    await call.answer()


@router.message(StateFilter(AddAccountFSM.waiting_phone))
async def fsm_phone_received(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    phone = message.text.strip()
    if not phone:
        await message.answer("Отправьте корректный номер.")
        return

    await state.update_data(phone=phone)
    await state.set_state(AddAccountFSM.waiting_token)
    await message.answer(
        f"Номер: <code>{phone}</code>\n\n"
        "Теперь отправьте <b>токен</b> для этого аккаунта.\n"
        "Если токена нет — отправьте <code>-</code>.",
    )


@router.message(StateFilter(AddAccountFSM.waiting_token))
async def fsm_token_received(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    phone = data.get("phone", "")
    token = message.text.strip()
    if token == "-":
        token = ""

    cfg = load_config()
    cfg.setdefault("accounts", []).append({"phone": phone, "token": token})
    save_config(cfg)

    await state.clear()
    await message.answer(
        f"Аккаунт <code>{phone}</code> добавлен.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="К аккаунтам", callback_data="menu_accounts")],
            [_back_button()],
        ]),
    )


# ═════════════════════════════════════════════════════════════
#  2. НАСТРОЙКА ГРУПП (ЧАТЫ)
# ═════════════════════════════════════════════════════════════

@router.callback_query(F.data == "menu_groups")
async def cb_groups_menu(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return

    cfg = load_config()
    accounts = cfg.get("accounts", [])

    if not accounts:
        await call.message.edit_text(
            "<b>Настройка групп</b>\n\n"
            "<i>Сначала добавьте хотя бы один аккаунт.</i>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_back_button()]]),
        )
        await call.answer()
        return

    await call.message.edit_text(
        "<b>Настройка групп</b>\n\n"
        "Загрузка списка чатов, подождите..."
    )
    await call.answer()

    # Загружаем чаты в потоке, чтобы не блокировать event loop бота
    acc = accounts[0]
    phone, token = acc.get("phone", ""), acc.get("token", "")

    try:
        all_chats = await asyncio.to_thread(get_chats_list, phone, token)
    except Exception as e:
        await call.message.edit_text(
            f"<b>Ошибка загрузки чатов</b>\n<code>{_escape_html(str(e))}</code>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_back_button()]]),
        )
        return

    # Фильтруем: только группы и каналы, без личных диалогов
    chats = [c for c in all_chats if "Личные" not in c.get("type", "")]

    if not chats:
        await call.message.edit_text(
            "<b>Настройка групп</b>\n\n"
            "<i>Группы не найдены на аккаунте.</i>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_back_button()]]),
        )
        return

    # Сохраняем чаты в FSM data для пагинации
    await state.update_data(chats_cache=chats)
    await _show_chats_page(call.message, state, page=0)


async def _show_chats_page(message: Message, state: FSMContext, page: int):
    """Отображает страницу со списком чатов."""
    data = await state.get_data()
    chats: list[dict] = data.get("chats_cache", [])
    cfg = load_config()
    source_id = cfg.get("source_id", "")
    dest_ids = cfg.get("destination_ids", [])

    total_pages = max(1, ceil(len(chats) / CHATS_PER_PAGE))
    page = max(0, min(page, total_pages - 1))

    start = page * CHATS_PER_PAGE
    end = start + CHATS_PER_PAGE
    page_chats = chats[start:end]

    lines = [
        f"<b>Список чатов</b>  ({page + 1}/{total_pages})\n",
        f"Источник: <code>{source_id or '—'}</code>",
        f"Назначения: <code>{', '.join(dest_ids) if dest_ids else '—'}</code>\n",
    ]

    buttons: list[list[InlineKeyboardButton]] = []
    for c in page_chats:
        cid = c["id"]
        title = c["title"][:30]

        # Определяем текущую роль
        if cid == source_id:
            role_tag = " [Источ.]"
        elif cid in dest_ids:
            role_tag = " [Назнач.]"
        else:
            role_tag = ""

        buttons.append([
            InlineKeyboardButton(
                text=f"{title}{role_tag}",
                callback_data=f"chat_pick:{cid}",
            )
        ])

    # Навигация по страницам
    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="« Пред.", callback_data=f"chats_page:{page - 1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(text="След. »", callback_data=f"chats_page:{page + 1}"))
    if nav_row:
        buttons.append(nav_row)

    buttons.append([_back_button()])

    await message.edit_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("chats_page:"))
async def cb_chats_page(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    page = int(call.data.split(":")[1])
    await _show_chats_page(call.message, state, page)
    await call.answer()


# ── Назначение роли чату ───────────────────────────────────

@router.callback_query(F.data.startswith("chat_pick:"))
async def cb_chat_pick(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return

    chat_id = call.data.split(":")[1]

    # Найдём название чата из кеша
    data = await state.get_data()
    chats: list[dict] = data.get("chats_cache", [])
    chat_title = chat_id
    for c in chats:
        if c["id"] == chat_id:
            chat_title = c["title"]
            break

    cfg = load_config()
    source_id = cfg.get("source_id", "")
    dest_ids = cfg.get("destination_ids", [])

    # Текущая роль
    if chat_id == source_id:
        role = "Источник"
    elif chat_id in dest_ids:
        role = "Назначение"
    else:
        role = "Не используется"

    await call.message.edit_text(
        f"<b>{_escape_html(chat_title)}</b>\n"
        f"ID: <code>{chat_id}</code>\n"
        f"Текущая роль: <b>{role}</b>\n\n"
        "Выберите действие:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Сделать Источником", callback_data=f"chat_role:src:{chat_id}")],
            [InlineKeyboardButton(text="Сделать Назначением", callback_data=f"chat_role:dst:{chat_id}")],
            [InlineKeyboardButton(text="Не использовать", callback_data=f"chat_role:none:{chat_id}")],
            [InlineKeyboardButton(text="« К списку чатов", callback_data="chats_page:0")],
        ]),
    )
    await call.answer()


@router.callback_query(F.data.startswith("chat_role:"))
async def cb_chat_role(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return

    parts = call.data.split(":")
    role = parts[1]       # src / dst / none
    chat_id = parts[2]

    cfg = load_config()

    if role == "src":
        cfg["source_id"] = chat_id
        # Убираем из назначений, если был там
        if chat_id in cfg.get("destination_ids", []):
            cfg["destination_ids"].remove(chat_id)
        save_config(cfg)
        await call.answer("Установлен как Источник.", show_alert=True)

    elif role == "dst":
        # Убираем из source, если был
        if cfg.get("source_id") == chat_id:
            cfg["source_id"] = ""
        dest = cfg.setdefault("destination_ids", [])
        if chat_id not in dest:
            dest.append(chat_id)
        save_config(cfg)
        await call.answer("Добавлен в Назначения.", show_alert=True)

    elif role == "none":
        if cfg.get("source_id") == chat_id:
            cfg["source_id"] = ""
        if chat_id in cfg.get("destination_ids", []):
            cfg["destination_ids"].remove(chat_id)
        save_config(cfg)
        await call.answer("Роль снята.", show_alert=True)

    # Вернуться к списку
    await _show_chats_page(call.message, state, page=0)


# ═════════════════════════════════════════════════════════════
#  3. ЗАПУСК / ОСТАНОВКА
# ═════════════════════════════════════════════════════════════

@router.callback_query(F.data == "menu_control")
async def cb_control_menu(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return

    cfg = load_config()
    source = cfg.get("source_id", "—") or "—"
    dests = cfg.get("destination_ids", [])
    accs = cfg.get("accounts", [])

    running = cloner_core is not None and cloner_core.is_running

    status = "Работает" if running else "Остановлен"

    lines = [
        "<b>Управление клонатором</b>\n",
        f"Статус: <b>{status}</b>",
        f"Аккаунтов: <b>{len(accs)}</b>",
        f"Источник: <code>{source}</code>",
        f"Назначений: <b>{len(dests)}</b>",
    ]

    buttons: list[list[InlineKeyboardButton]] = []
    if running:
        buttons.append([InlineKeyboardButton(text="Остановить", callback_data="cloner_stop")])
    else:
        buttons.append([InlineKeyboardButton(text="Запустить", callback_data="cloner_start")])
    buttons.append([_back_button()])

    await call.message.edit_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )
    await call.answer()


@router.callback_query(F.data == "cloner_start")
async def cb_cloner_start(call: CallbackQuery):
    global cloner_core, cloner_thread
    if not is_admin(call.from_user.id):
        return

    if cloner_core and cloner_core.is_running:
        await call.answer("Уже запущен.", show_alert=True)
        return

    cfg = load_config()
    accounts = cfg.get("accounts", [])
    source_id = cfg.get("source_id", "")
    dest_ids = cfg.get("destination_ids", [])

    if not accounts:
        await call.answer("Нет аккаунтов.", show_alert=True)
        return
    if not source_id:
        await call.answer("Источник не задан.", show_alert=True)
        return
    if not dest_ids:
        await call.answer("Назначения не заданы.", show_alert=True)
        return

    # Сбрасываем буфер логов при новом запуске
    global _log_message_id
    with _log_lock:
        _log_lines.clear()
    _log_message_id = None

    # Callback для логов: шлём в Telegram
    main_loop = asyncio.get_running_loop()

    def log_callback(text: str):
        logger.info(f"[CLONER] {text}")
        asyncio.run_coroutine_threadsafe(send_log(text), main_loop)

    cloner_core = ClonerCore(log_callback=log_callback)

    def _worker():
        cloner_core.start_bot(accounts, source_id, dest_ids)

    cloner_thread = threading.Thread(target=_worker, daemon=True, name="ClonerThread")
    cloner_thread.start()

    await call.answer("Клонатор запущен.", show_alert=True)
    # Обновляем меню
    await cb_control_menu(call)


@router.callback_query(F.data == "cloner_stop")
async def cb_cloner_stop(call: CallbackQuery):
    global cloner_core, cloner_thread
    if not is_admin(call.from_user.id):
        return

    if cloner_core is None or not cloner_core.is_running:
        await call.answer("Не запущен.", show_alert=True)
        return

    cloner_core.stop_bot()
    await call.answer("Остановка...", show_alert=True)

    # Ждём завершения потока (макс. 10 сек)
    if cloner_thread and cloner_thread.is_alive():
        cloner_thread.join(timeout=10)

    cloner_core = None
    cloner_thread = None

    await cb_control_menu(call)


# ─────────────────────────────────────────────────────────────
#  Запуск
# ─────────────────────────────────────────────────────────────

async def main():
    logger.info("Бот запускается...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
