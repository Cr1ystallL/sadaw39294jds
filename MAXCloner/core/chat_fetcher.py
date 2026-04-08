import asyncio
import types
from typing import Callable

from pymax import MaxClient
from pymax.payloads import UserAgentPayload

from .cloner import _apply_patches


def fetch_chats(phone: str, token: str, log_callback: Callable[[str], None], on_done: Callable[[], None]):
    """
    Подключается к аккаунту, достаёт список всех чатов/групп/каналов
    и выводит их через log_callback. Вызывается из отдельного потока.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    ua = UserAgentPayload(device_type="WEB", app_version="25.12.13")
    phone_clean = phone.strip().replace(" ", "").replace("-", "")
    client = MaxClient(phone=phone_clean, token=token if token else None, work_dir="cache", headers=ua)
    _apply_patches(client)

    @client.on_start
    async def on_start():
        log_callback("\n====== ВАШИ ЧАТЫ И ГРУППЫ ======")
        chat_lists = []

        if client.dialogs:
            chat_lists.append(("Личные (Dialogs)", client.dialogs))
        if client.chats:
            items = client.chats.values() if isinstance(client.chats, dict) else client.chats
            chat_lists.append(("Группы (Chats)", items))
        if client.channels:
            items = client.channels.values() if isinstance(client.channels, dict) else client.channels
            chat_lists.append(("Каналы (Channels)", items))

        for category_name, entries in chat_lists:
            log_callback(f"\n--- {category_name} ---")
            for d in entries:
                d_id = getattr(d, "id", None) or getattr(d, "chat_id", None)
                title = "Без названия"
                if hasattr(d, "title") and d.title:
                    title = d.title
                elif hasattr(d, "name") and d.name:
                    title = d.name
                log_callback(f"ID: {d_id}  |  Название: {title}")

        log_callback("===============================\n")
        await client.close()

    try:
        loop.run_until_complete(client.start())
    except (SystemExit, Exception):
        pass
    finally:
        on_done()

def get_chats_list(phone: str, token: str) -> list[dict]:
    """
    Подключается к аккаунту и возвращает список всех чатов в виде словарей:
    [{"id": ..., "title": ..., "type": ...}, ...]
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    ua = UserAgentPayload(device_type="WEB", app_version="25.12.13")
    phone_clean = phone.strip().replace(" ", "").replace("-", "")
    client = MaxClient(phone=phone_clean, token=token if token else None, work_dir="cache", headers=ua)
    _apply_patches(client)

    result_chats = []

    @client.on_start
    async def on_start():
        chat_lists = []

        if client.dialogs:
            chat_lists.append(("Личные (Dialogs)", client.dialogs))
        if client.chats:
            items = client.chats.values() if isinstance(client.chats, dict) else client.chats
            chat_lists.append(("Группы (Chats)", items))
        if client.channels:
            items = client.channels.values() if isinstance(client.channels, dict) else client.channels
            chat_lists.append(("Каналы (Channels)", items))

        for category_name, entries in chat_lists:
            for d in entries:
                d_id = getattr(d, "id", None) or getattr(d, "chat_id", None)
                title = "Без названия"
                if hasattr(d, "title") and d.title:
                    title = d.title
                elif hasattr(d, "name") and d.name:
                    title = d.name
                
                result_chats.append({
                    "id": str(d_id),
                    "title": title,
                    "type": category_name
                })

        await client.close()

    try:
        loop.run_until_complete(client.start())
    except (SystemExit, Exception):
        pass
    
    return result_chats

