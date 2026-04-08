import asyncio
import random
import types
from typing import Callable

from pymax import MaxClient, Message
from pymax.payloads import UserAgentPayload


async def _noop_notification(*a, **kw):
    """Заглушка: предотвращает дедлок внутри _recv_loop pymax."""
    pass


def _apply_patches(client: MaxClient):
    """
    Применяет monkey-patch'и к экземпляру MaxClient для исправления
    известных багов библиотеки pymax.
    """
    # 1. Фикс дедлока: _send_notification_response вызывает _send_and_wait
    #    внутри _recv_loop, что блокирует приём и создаёт deadlock.
    client._send_notification_response = _noop_notification

    # 2. Фикс растущего кэша: _sync аппендит в списки без очистки,
    #    что при реконнекте приводит к бесконечному росту.
    original_sync = client._sync.__func__

    async def patched_sync(self_client, user_agent=None, _orig=original_sync):
        self_client.dialogs.clear()
        self_client.chats.clear()
        self_client.channels.clear()
        return await _orig(self_client, user_agent)

    client._sync = types.MethodType(patched_sync, client)


class ClonerCore:
    """Ядро клонатора: управляет аккаунтами и логикой зеркалирования."""

    def __init__(self, log_callback: Callable[[str], None]):
        self.log = log_callback
        self.agents: list[MaxClient] = []
        self.source_id: str | None = None
        self.dest_ids: list[str] = []

        self.loop = asyncio.new_event_loop()
        self.is_running = False

        self.last_random_agent_phone: str | None = None
        
        # Маппинг сообщений для реплаев: { "source_msg_id": { "dest_chat_id": dest_msg_id } }
        self.msg_map: dict[str, dict[str, int]] = {}

    # ------------------------------------------------------------------ #
    #                        Публичные методы                             #
    # ------------------------------------------------------------------ #

    def start_bot(self, accounts: list[dict], source_id: str, dest_ids: list[str]):
        """Точка входа, вызываемая из отдельного потока GUI."""
        self.source_id = source_id.strip()
        self.dest_ids = [d.strip() for d in dest_ids if d.strip()]

        if not self.dest_ids:
            self.log("Внимание: Назначения (Destination) не указаны!")

        asyncio.set_event_loop(self.loop)
        self.is_running = True

        try:
            self.loop.run_until_complete(self._run_clients(accounts))
        except asyncio.CancelledError:
            self.log("Работа цикла отменена.")
        except Exception as e:
            self.log(f"Критическая ошибка цикла: {e}")
        finally:
            self.is_running = False

    def stop_bot(self):
        """Безопасная остановка бота (вызывается из GUI-потока)."""
        self.is_running = False
        self.log("Остановка бота... Отключаем клиентов.")

        async def _shutdown():
            for c in self.agents:
                try:
                    await c.close()
                except Exception:
                    pass
            await asyncio.sleep(0.5)
            self.loop.stop()

        if self.loop.is_running():
            asyncio.run_coroutine_threadsafe(_shutdown(), self.loop)

    # ------------------------------------------------------------------ #
    #                        Внутренняя логика                            #
    # ------------------------------------------------------------------ #

    async def _run_clients(self, accounts: list[dict]):
        ua = UserAgentPayload(device_type="WEB", app_version="25.12.13")

        self.log("Инициализация клиентов с сессиями...")
        for acc in accounts:
            phone = acc.get("phone", "").strip()
            token = acc.get("token", "").strip()
            
            client = MaxClient(
                phone=phone,
                token=token if token else None,
                work_dir="cache",
                headers=ua,
                reconnect=True,
            )
            client.tracked_phone = phone
            _apply_patches(client)
            self._register_handlers(client)
            self.agents.append(client)

        start_tasks = [asyncio.create_task(c.start()) for c in self.agents]
        for c in self.agents:
            self.log(f"Ожидание запуска аккаунта {c.tracked_phone}...")

        await asyncio.gather(*start_tasks)

    def _register_handlers(self, client: MaxClient):
        @client.on_start
        async def on_start():
            u_id = getattr(client.me, "id", "?")
            self.log(f"[+] {client.tracked_phone} успешно в сети. (ID: {u_id})")

        @client.on_message()
        async def on_message_received(msg: Message):
            if not self.is_running:
                return

            chat_id = msg.chat_id
            sender = msg.sender
            text = msg.text or ""

            # Проверяем, из чата-источника ли пришло это сообщение
            if str(chat_id) != str(self.source_id):
                return

            # Игнорируем совсем пустые сообщения (без текста и без медиа)
            if not text and not getattr(msg, "attaches", None):
                return

            self.log(f"\n[Событие] Новое сообщение в Источнике (от {sender})")

            self.log(f"\n[Событие] Новое сообщение в Источнике (от {sender})")

            # Извлечение информации о реплае (или форварде)
            reply_to_id = None
            if getattr(msg, "link", None):
                link_msg = getattr(msg.link, "message", None)
                if link_msg:
                    reply_to_id = getattr(link_msg, "id", None)
            
            self.log(f"[DEBUG] msg.link: {getattr(msg, 'link', None)}")
            self.log(f"[DEBUG] Extracted reply_to_id: {reply_to_id}")

            # --- 1. Загрузка вложений ---
            parsed_attachments = []
            files_to_cleanup = []

            if getattr(msg, "attaches", None) and len(msg.attaches) > 0:
                import uuid
                import os
                import aiohttp
                import shutil
                from pymax.files import Photo, Video, File

                self.log(" -> Обнаружены вложения, загрузка...")
                for a in msg.attaches:
                    try:
                        url = None
                        atype = type(a).__name__
                        orig_name = "file.dat"
                        file_cls = None
                        
                        if atype == "PhotoAttach":
                            url = getattr(a, "base_url", None) or getattr(a, "url", None)
                            if url and "preview=true" in url:
                                url = url.replace("preview=true", "")
                                
                            orig_name = getattr(a, "name", f"photo_{uuid.uuid4().hex[:6]}.jpg")
                            if not orig_name.endswith(".jpg") and not orig_name.endswith(".png"):
                                orig_name += ".jpg"
                            file_cls = Photo
                            
                        elif atype == "VideoAttach":
                            v_id = getattr(a, "video_id", None)
                            if v_id:
                                vreq = await client.get_video_by_id(msg.chat_id, msg.id, v_id)
                                url = getattr(vreq, "url", None)
                            orig_name = getattr(a, "name", f"video_{uuid.uuid4().hex[:6]}.mp4")
                            if not orig_name.endswith(".mp4"):
                                orig_name += ".mp4"
                            file_cls = Video
                            
                        elif atype in ("FileAttach", "DocumentAttach"):
                            f_id = getattr(a, "file_id", None)
                            if f_id:
                                freq = await client.get_file_by_id(msg.chat_id, msg.id, f_id)
                                url = getattr(freq, "url", None)
                            orig_name = getattr(a, "name", "file.dat")
                            file_cls = File
                            
                        elif atype == "AudioAttach":
                            url = getattr(a, "url", None)
                            orig_name = getattr(a, "name", f"audio_{uuid.uuid4().hex[:6]}.mp3")
                            file_cls = File
                            
                        if url and file_cls:
                            # Обязательно в отдельную папку, чтобы имя файла было оригинально чистым
                            tmp_dir = os.path.join("cache", uuid.uuid4().hex)
                            os.makedirs(tmp_dir, exist_ok=True)
                            filename = os.path.join(tmp_dir, orig_name)
                            
                            async with aiohttp.ClientSession() as session:
                                async with session.get(url) as resp:
                                    if resp.status == 200:
                                        data = await resp.read()
                                        with open(filename, "wb") as f:
                                            f.write(data)
                                        parsed_attachments.append(file_cls(path=filename))
                                        files_to_cleanup.append(tmp_dir)
                    except Exception as e:
                        self.log(f"   [ERROR] Ошибка загрузки медиа: {e}")

            # --- 2. Проверяем, «свой» ли аккаунт ---
            sender_client = None
            for c in self.agents:
                c_id = getattr(c.me, "id", None)
                if c_id is not None and str(c_id) == str(sender):
                    sender_client = c
                    break

            if sender_client:
                self.log(f" -> Отправитель — НАШ ({sender_client.tracked_phone})")
                asyncio.create_task(self._broadcast(sender_client, text, msg.id, reply_to_id, parsed_attachments, files_to_cleanup))
            else:
                self.log(f" -> Отправитель — ЧУЖОЙ (не из сетки)")
                available = [c for c in self.agents if getattr(c, "me", None)]

                if not available:
                    self.log("Ошибка: Нет активных аккаунтов!")
                    return

                # Исключаем последнего случайного, чтобы не повторяться подряд
                if len(available) > 1 and self.last_random_agent_phone:
                    candidates = [
                        c for c in available
                        if c.tracked_phone != self.last_random_agent_phone
                    ]
                    if candidates:
                        available = candidates

                chosen = random.choice(available)
                self.last_random_agent_phone = chosen.tracked_phone
                self.log(f" -> Выбран случайный: {chosen.tracked_phone}")
                asyncio.create_task(self._broadcast(chosen, text, msg.id, reply_to_id, parsed_attachments, files_to_cleanup))

    async def _broadcast(self, client: MaxClient, text: str, source_msg_id: int, reply_to_id: int | None = None, attachments: list = None, files_to_cleanup: list = None):
        """Рассылает текст от имени client во все чаты назначения с поддержкой реплаев."""
        self.log(f"[DEBUG] _broadcast source_msg_id: {source_msg_id}, reply_to_id_requested: {reply_to_id}")
        self.log(f"[DEBUG] msg_map status: {self.msg_map}")
        
        for dst in self.dest_ids:
            try:
                dest_reply_id = None
                if reply_to_id is not None:
                    # Ищем ID сообщения-реплая в этом чате назначения
                    str_reply_id = str(reply_to_id)
                    if str_reply_id in self.msg_map and dst in self.msg_map[str_reply_id]:
                        dest_reply_id = self.msg_map[str_reply_id][dst]
                        self.log(f"[DEBUG] FOUND destination reply id for {dst}: {dest_reply_id}")
                    else:
                        self.log(f"[DEBUG] NOT FOUND destination reply id for {dst} (reply_to={str_reply_id})")

                self.log(f"[DEBUG] Sending to {dst} with reply_to={dest_reply_id}")
                sent_msg = await client.send_message(
                    chat_id=int(dst), 
                    text=text, 
                    reply_to=dest_reply_id,
                    attachments=attachments if attachments else None
                )
                self.log(f"   [OK] Переслано в {dst}")
                
                # Сохраняем маппинг
                if sent_msg and hasattr(sent_msg, "id"):
                    str_source_id = str(source_msg_id)
                    if str_source_id not in self.msg_map:
                        self.msg_map[str_source_id] = {}
                    self.msg_map[str_source_id][dst] = sent_msg.id
                    self.log(f"[DEBUG] MAP UPDATED: {str_source_id} -> {dst}:{sent_msg.id}")
                    
            except Exception as e:
                self.log(f"   [ERROR] Ошибка отправки в {dst}: {e}")
            await asyncio.sleep(random.uniform(0.5, 1.5))
            
        # Удаляем временные медиа-файлы после рассылки
        if files_to_cleanup:
            import os
            import shutil
            for f in files_to_cleanup:
                try:
                    if os.path.exists(f):
                        shutil.rmtree(f)
                except Exception as e:
                    self.log(f"   [ERROR] Не удалось удалить временный каталог {f}: {e}")
