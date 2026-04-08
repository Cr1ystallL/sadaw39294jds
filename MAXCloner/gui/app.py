import customtkinter as ctk
import threading
import datetime

from core import ClonerCore, fetch_chats, get_chats_list, load_config, save_config

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class MaxClonerGUI(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("MAX Cloner (Mirror Bot)")
        self.geometry("1000x700")
        self.minsize(900, 600)

        # Config state
        self.config = load_config()
        self.accounts = self.config.get("accounts", [])
        
        # We store selection as sets/lists
        self.source_id = self.config.get("source_id", "")
        self.destination_ids = self.config.get("destination_ids", [])

        self.cloner_thread = None
        self.core = None

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_frames()

        self.select_frame("main")

    def save_current_config(self):
        self.config["accounts"] = self.accounts
        self.config["source_id"] = self.source_id
        self.config["destination_ids"] = self.destination_ids
        save_config(self.config)

    # ------------------------------------------------------------------ #
    #                           UI: Sidebar                               #
    # ------------------------------------------------------------------ #

    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(4, weight=1)

        # Title
        ctk.CTkLabel(
            self.sidebar, text="MAX Cloner",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#00a8ff"
        ).grid(row=0, column=0, padx=20, pady=(20, 30))

        # Buttons
        self.nav_main_btn = ctk.CTkButton(
            self.sidebar, text="Главная",
            fg_color="transparent", text_color=("gray10", "gray90"), hover_color=("gray70", "gray30"),
            anchor="w", command=lambda: self.select_frame("main")
        )
        self.nav_main_btn.grid(row=1, column=0, padx=20, pady=10, sticky="ew")

        self.nav_accs_btn = ctk.CTkButton(
            self.sidebar, text="Аккаунты",
            fg_color="transparent", text_color=("gray10", "gray90"), hover_color=("gray70", "gray30"),
            anchor="w", command=lambda: self.select_frame("accounts")
        )
        self.nav_accs_btn.grid(row=2, column=0, padx=20, pady=10, sticky="ew")

        self.nav_groups_btn = ctk.CTkButton(
            self.sidebar, text="Группы",
            fg_color="transparent", text_color=("gray10", "gray90"), hover_color=("gray70", "gray30"),
            anchor="w", command=lambda: self.select_frame("groups")
        )
        self.nav_groups_btn.grid(row=3, column=0, padx=20, pady=10, sticky="ew")


    def select_frame(self, name: str):
        # Reset colors
        self.nav_main_btn.configure(fg_color="transparent")
        self.nav_accs_btn.configure(fg_color="transparent")
        self.nav_groups_btn.configure(fg_color="transparent")

        # Hide all frames
        self.frame_main.grid_forget()
        self.frame_accounts.grid_forget()
        self.frame_groups.grid_forget()

        if name == "main":
            self.nav_main_btn.configure(fg_color=("gray75", "gray25"))
            self.frame_main.grid(row=0, column=1, sticky="nsew")
            self._update_main_labels()
        elif name == "accounts":
            self.nav_accs_btn.configure(fg_color=("gray75", "gray25"))
            self.frame_accounts.grid(row=0, column=1, sticky="nsew")
        elif name == "groups":
            self.nav_groups_btn.configure(fg_color=("gray75", "gray25"))
            self.frame_groups.grid(row=0, column=1, sticky="nsew")
            self._refresh_groups_account_view()

    def _build_frames(self):
        # Main Frame setup
        self.frame_main = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_main.grid_columnconfigure(0, weight=1)
        self.frame_main.grid_rowconfigure(2, weight=1)

        self._build_main_tab()

        # Accounts Frame setup
        self.frame_accounts = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_accounts.grid_columnconfigure(0, weight=1)
        self.frame_accounts.grid_rowconfigure(2, weight=1)
        
        self._build_accounts_tab()

        # Groups Frame setup
        self.frame_groups = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_groups.grid_columnconfigure(0, weight=1)
        self.frame_groups.grid_rowconfigure(1, weight=1)

        self._build_groups_tab()


    # ------------------------------------------------------------------ #
    #                           Tab: Main                                 #
    # ------------------------------------------------------------------ #

    def _build_main_tab(self):
        title = ctk.CTkLabel(self.frame_main, text="Управление клонером", font=ctk.CTkFont(size=20, weight="bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        info_frame = ctk.CTkFrame(self.frame_main)
        info_frame.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        
        self.lbl_main_source = ctk.CTkLabel(info_frame, text="Источник: Не выбран", font=ctk.CTkFont(weight="bold"), text_color="#2ecc71")
        self.lbl_main_source.pack(anchor="w", padx=10, pady=5)
        
        self.lbl_main_dests = ctk.CTkLabel(info_frame, text="Назначения (0): Не выбраны", font=ctk.CTkFont(weight="bold"), text_color="#3498db")
        self.lbl_main_dests.pack(anchor="w", padx=10, pady=5)

        self.lbl_main_accs = ctk.CTkLabel(info_frame, text=f"Аккаунтов для работы: {len(self.accounts)}")
        self.lbl_main_accs.pack(anchor="w", padx=10, pady=5)

        # Logs
        log_frame = ctk.CTkFrame(self.frame_main)
        log_frame.grid(row=2, column=0, padx=20, pady=10, sticky="nsew")
        log_frame.grid_columnconfigure(0, weight=1)
        log_frame.grid_rowconfigure(0, weight=1)

        self.log_box = ctk.CTkTextbox(log_frame, state="disabled", fg_color="#1E1E1E")
        self.log_box.grid(row=0, column=0, sticky="nsew")
        self.log("Добро пожаловать в MAX Cloner!")
        self.log("Перейдите во вкладку 'Аккаунты' для настройки сетки.")
        self.log("Перейдите во вкладку 'Группы' для выбора источников и назначений.")

        # Controls
        ctrl_frame = ctk.CTkFrame(self.frame_main, fg_color="transparent")
        ctrl_frame.grid(row=3, column=0, padx=20, pady=20, sticky="ew")
        
        self.start_btn = ctk.CTkButton(
            ctrl_frame, text="СТАРТ",
            fg_color="#2ecc71", hover_color="#27ae60", text_color="black", font=ctk.CTkFont(weight="bold"),
            command=self._on_start, height=40
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.stop_btn = ctk.CTkButton(
            ctrl_frame, text="СТОП",
            fg_color="#e74c3c", hover_color="#c0392b", text_color="white", font=ctk.CTkFont(weight="bold"),
            command=self._on_stop, state="disabled", height=40
        )
        self.stop_btn.pack(side="right", fill="x", expand=True, padx=(10, 0))

    def _update_main_labels(self):
        self.lbl_main_accs.configure(text=f"Аккаунтов для работы: {len(self.accounts)}")
        src_text = self.source_id if self.source_id else "Не выбран"
        self.lbl_main_source.configure(text=f"Источник: {src_text}")
        
        dst_text = ", ".join(self.destination_ids) if self.destination_ids else "Не выбраны"
        self.lbl_main_dests.configure(text=f"Назначения ({len(self.destination_ids)}): {dst_text}")

    # ------------------------------------------------------------------ #
    #                           Tab: Accounts                             #
    # ------------------------------------------------------------------ #

    def _build_accounts_tab(self):
        title = ctk.CTkLabel(self.frame_accounts, text="Управление аккаунтами", font=ctk.CTkFont(size=20, weight="bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        add_frame = ctk.CTkFrame(self.frame_accounts)
        add_frame.grid(row=1, column=0, padx=20, pady=10, sticky="ew")

        self.acc_entry = ctk.CTkEntry(add_frame, placeholder_text="Номер телефона (например: +79...)", width=250)
        self.acc_entry.pack(side="left", padx=10, pady=10)

        self.token_entry = ctk.CTkEntry(add_frame, placeholder_text="Токен авторизации (необязательно)", width=250)
        self.token_entry.pack(side="left", padx=10, pady=10)

        self.add_acc_btn = ctk.CTkButton(add_frame, text="Добавить номер", command=self._on_add_account)
        self.add_acc_btn.pack(side="left", padx=10, pady=10)
        
        info_lbl = ctk.CTkLabel(
            self.frame_accounts, 
            text="* Токен можно достать через Инструменты разработчика (F12) в браузере -> Application -> Local Storage (или Cookies)\nна сайте веб-версии мессенджера (например, web.vk.me или icq.com).",
            text_color="gray"
        )
        info_lbl.grid(row=2, column=0, padx=20, pady=0, sticky="w")

        # Accounts List
        self.acc_list_frame = ctk.CTkScrollableFrame(self.frame_accounts)
        self.acc_list_frame.grid(row=3, column=0, padx=20, pady=10, sticky="nsew")
        
        self._refresh_accounts_list()

    def _on_add_account(self):
        phone = self.acc_entry.get().strip().replace(" ", "").replace("-", "")
        token = self.token_entry.get().strip()
        if phone:
            # Check if exists
            exists = any(acc.get("phone") == phone for acc in self.accounts)
            if not exists:
                self.accounts.append({"phone": phone, "token": token})
                self.acc_entry.delete(0, "end")
                self.token_entry.delete(0, "end")
                self.save_current_config()
                self._refresh_accounts_list()
                self.log(f"Добавлен аккаунт: {phone}")

    def _remove_account(self, phone: str):
        self.accounts = [acc for acc in self.accounts if acc.get("phone") != phone]
        self.save_current_config()
        self._refresh_accounts_list()
        self.log(f"Удален аккаунт: {phone}")

    def _refresh_accounts_list(self):
        for widget in self.acc_list_frame.winfo_children():
            widget.destroy()

        if not self.accounts:
            ctk.CTkLabel(self.acc_list_frame, text="Нет добавленных аккаунтов.", text_color="gray").pack(pady=20)
            return

        for acc in self.accounts:
            row = ctk.CTkFrame(self.acc_list_frame, fg_color="#2c3e50")
            row.pack(fill="x", padx=5, pady=5)

            phone = acc.get("phone", "")
            has_token = bool(acc.get("token"))
            tk_txt = " (Есть токен)" if has_token else " (Нет токена)"

            ctk.CTkLabel(row, text=phone, font=ctk.CTkFont(weight="bold")).pack(side="left", padx=15, pady=10)
            ctk.CTkLabel(row, text=tk_txt, text_color="gray").pack(side="left")
            
            btn = ctk.CTkButton(
                row, text="Удалить", width=80, 
                fg_color="#e74c3c", hover_color="#c0392b",
                command=lambda a=phone: self._remove_account(a)
            )
            btn.pack(side="right", padx=15, pady=10)

    # ------------------------------------------------------------------ #
    #                           Tab: Groups                               #
    # ------------------------------------------------------------------ #

    def _build_groups_tab(self):
        top_frame = ctk.CTkFrame(self.frame_groups)
        top_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")

        ctk.CTkLabel(top_frame, text="Загрузка чатов аккаунта:", font=ctk.CTkFont(size=14)).pack(side="left", padx=10, pady=10)
        
        self.group_acc_var = ctk.StringVar(value="")
        self.group_acc_dropdown = ctk.CTkOptionMenu(top_frame, variable=self.group_acc_var, values=["Нет аккаунтов"])
        self.group_acc_dropdown.pack(side="left", padx=10, pady=10)

        self.load_groups_btn = ctk.CTkButton(top_frame, text="Загрузить чаты", command=self._on_load_groups)
        self.load_groups_btn.pack(side="left", padx=10, pady=10)

        self.groups_loading_lbl = ctk.CTkLabel(top_frame, text="", text_color="yellow")
        self.groups_loading_lbl.pack(side="left", padx=10, pady=10)

        self.groups_scroll = ctk.CTkScrollableFrame(self.frame_groups)
        self.groups_scroll.grid(row=1, column=0, padx=20, pady=10, sticky="nsew")
        ctk.CTkLabel(self.groups_scroll, text="Выберите аккаунт и нажмите 'Загрузить чаты'").pack(pady=20)

    def _refresh_groups_account_view(self):
        if not self.accounts:
            self.group_acc_dropdown.configure(values=["Нет аккаунтов"])
            self.group_acc_var.set("Нет аккаунтов")
            self.load_groups_btn.configure(state="disabled")
        else:
            phones = [acc.get("phone", "") for acc in self.accounts]
            self.group_acc_dropdown.configure(values=phones)
            if self.group_acc_var.get() not in phones:
                self.group_acc_var.set(phones[0])
            self.load_groups_btn.configure(state="normal")

    def _on_load_groups(self):
        acc_phone = self.group_acc_var.get()
        if not acc_phone or acc_phone == "Нет аккаунтов":
            return
        
        self.load_groups_btn.configure(state="disabled")
        self.groups_loading_lbl.configure(text="Загрузка... Пожалуйста, подождите.")
        
        # Clear current view
        for widget in self.groups_scroll.winfo_children():
            widget.destroy()

        token = ""
        for acc in self.accounts:
            if acc.get("phone") == acc_phone:
                token = acc.get("token", "")
                break

        threading.Thread(target=self._fetch_groups_thread, args=(acc_phone, token), daemon=True).start()

    def _fetch_groups_thread(self, phone: str, token: str):
        try:
            chats = get_chats_list(phone, token)
            self.after(0, self._render_groups_list, chats)
        except Exception as e:
            self.after(0, self._render_groups_error, str(e))
        finally:
            self.after(0, lambda: self.load_groups_btn.configure(state="normal"))
            self.after(0, lambda: self.groups_loading_lbl.configure(text=""))

    def _render_groups_error(self, err: str):
        for widget in self.groups_scroll.winfo_children():
            widget.destroy()
        ctk.CTkLabel(self.groups_scroll, text=f"Ошибка загрузки:\n{err}", text_color="red").pack(pady=20)

    def _render_groups_list(self, chats: list[dict]):
        for widget in self.groups_scroll.winfo_children():
            widget.destroy()

        if not chats:
            ctk.CTkLabel(self.groups_scroll, text="Чаты не найдены.").pack(pady=20)
            return

        for chat in chats:
            row = ctk.CTkFrame(self.groups_scroll)
            row.pack(fill="x", padx=5, pady=5)

            # Determine initial state
            cid = chat['id']
            initial_val = "none"
            if cid == self.source_id:
                initial_val = "source"
            elif cid in self.destination_ids:
                initial_val = "dest"

            self._update_group_row_color(row, initial_val)

            info_frame = ctk.CTkFrame(row, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True, padx=10, pady=10)

            ctk.CTkLabel(info_frame, text=chat['title'], font=ctk.CTkFont(weight="bold")).pack(anchor="w")
            ctk.CTkLabel(info_frame, text=f"ID: {cid} | Тип: {chat['type']}", text_color="gray", font=ctk.CTkFont(size=11)).pack(anchor="w")

            ctrl_frame = ctk.CTkFrame(row, fg_color="transparent")
            ctrl_frame.pack(side="right", padx=10, pady=10)

            var = ctk.StringVar(value=initial_val)

            # segmented button doesn't support changing colors for individual segments easily, 
            # so we use Radiobuttons
            
            def on_change(v=var, r=row, c_id=cid):
                val = v.get()
                self._update_group_row_color(r, val)
                self._update_config_from_selection(c_id, val)

            r1 = ctk.CTkRadioButton(ctrl_frame, text="Не использовать", variable=var, value="none", command=on_change)
            r1.pack(side="left", padx=5)

            r2 = ctk.CTkRadioButton(ctrl_frame, text="Источник", variable=var, value="source", command=on_change, fg_color="#2ecc71")
            r2.pack(side="left", padx=5)

            r3 = ctk.CTkRadioButton(ctrl_frame, text="Назначение", variable=var, value="dest", command=on_change, fg_color="#3498db")
            r3.pack(side="left", padx=5)

    def _update_group_row_color(self, row: ctk.CTkFrame, val: str):
        if val == "source":
            row.configure(fg_color="#18422B") # Dark green
        elif val == "dest":
            row.configure(fg_color="#1A3B5C") # Dark blue
        else:
            row.configure(fg_color="#2b2b2b") # Default dark
            
    def _update_config_from_selection(self, chat_id: str, val: str):
        # Remove from both
        if self.source_id == chat_id:
            self.source_id = ""
        if chat_id in self.destination_ids:
            self.destination_ids.remove(chat_id)

        # Add to appropriate
        if val == "source":
            self.source_id = chat_id
        elif val == "dest":
            self.destination_ids.append(chat_id)

        self.save_current_config()
        self._update_main_labels()


    # ------------------------------------------------------------------ #
    #                           Логирование                               #
    # ------------------------------------------------------------------ #

    def log(self, message: str):
        now = datetime.datetime.now().strftime("%H:%M:%S")
        formatted = f"[{now}] {message}\n"
        self.after(0, self._insert_log, formatted)

    def _insert_log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------------ #
    #                           Управление ботом                          #
    # ------------------------------------------------------------------ #

    def _on_start(self):
        if not self.source_id:
            self.log("Ошибка: Источник не выбран (Вкладка 'Группы')!")
            return
        if not self.destination_ids:
            self.log("Ошибка: Назначения не выбраны (Вкладка 'Группы')!")
            return
        if not self.accounts:
            self.log("Ошибка: Добавьте хотя бы один аккаунт!")
            return

        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")

        self.log("============== ЗАПУСК ==============")
        self.core = ClonerCore(log_callback=self.log)
        self.cloner_thread = threading.Thread(
            target=self.core.start_bot,
            args=(self.accounts, self.source_id, self.destination_ids),
            daemon=True,
        )
        self.cloner_thread.start()

    def _on_stop(self):
        self.log("Отправка команды остановки...")
        self.stop_btn.configure(state="disabled")
        if self.core:
            self.core.stop_bot()
        self.start_btn.configure(state="normal")
        self.log("============== ОСТАНОВЛЕНО ==============")
