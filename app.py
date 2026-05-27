"""
Практическая работа №5
Desktop-приложение "Менеджер заметок"
"""

import sqlite3
import re
import hashlib
import os
import csv
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timedelta

DB_PATH = "notes_app.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS roles (
            role_id INTEGER PRIMARY KEY AUTOINCREMENT,
            role_name TEXT UNIQUE NOT NULL
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            role_id INTEGER NOT NULL,
            dark_mode INTEGER DEFAULT 0,
            failed_attempts INTEGER DEFAULT 0,
            blocked_until TIMESTAMP DEFAULT NULL,
            FOREIGN KEY (role_id) REFERENCES roles(role_id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS notes (
            note_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    ''')
    
    cursor.execute("INSERT OR IGNORE INTO roles (role_id, role_name) VALUES (1, 'admin')")
    cursor.execute("INSERT OR IGNORE INTO roles (role_id, role_name) VALUES (2, 'user')")
    
    # Админ
    admin_hash = hashlib.sha256("Admin123!".encode()).hexdigest()
    cursor.execute('''
        INSERT INTO users (user_id, login, password, email, full_name, role_id)
        VALUES (1, 'admin', ?, 'admin@notes.com', 'Администратор', 1)
        ON CONFLICT(login) DO UPDATE SET password = excluded.password
    ''', (admin_hash,))
    
    # Обычный пользователь
    user_hash = hashlib.sha256("User123!".encode()).hexdigest()
    cursor.execute('''
        INSERT INTO users (user_id, login, password, email, full_name, role_id)
        VALUES (2, 'user', ?, 'user@notes.com', 'Обычный Пользователь', 2)
        ON CONFLICT(login) DO UPDATE SET password = excluded.password
    ''', (user_hash,))
    
    conn.commit()
    conn.close()
    print("База данных готова!")

def get_conn():
    return sqlite3.connect(DB_PATH)

def execute_query(query, params=(), fetch_one=False, fetch_all=False):
    conn = get_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(query, params)
        result = None
        if fetch_one:
            result = cursor.fetchone()
        elif fetch_all:
            result = cursor.fetchall()
        conn.commit()
        return result
    except Exception as e:
        print(f"Ошибка запроса: {e}")
        print(f"Запрос: {query}")
        raise
    finally:
        conn.close()

LOG_DIR = "logs"
if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)

def log_action(username, role, action, result):
    with open(os.path.join(LOG_DIR, "app.log"), "a", encoding="utf-8") as f:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f.write(f"[{timestamp}] [{username}] [{role}] [{action}] [{result}]\n")

def validate_email(email):
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def validate_password(password):
    if len(password) < 8:
        return False, "Пароль должен быть не менее 8 символов"
    if not re.search(r'[A-Z]', password):
        return False, "Пароль должен содержать заглавную букву"
    if not re.search(r'[0-9]', password):
        return False, "Пароль должен содержать цифру"
    if not re.search(r'[!@#$%^&*()]', password):
        return False, "Пароль должен содержать спецсимвол"
    return True, ""

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def register_user(login, password, email, full_name):
    if not validate_email(email):
        return False, "Неверный формат email"
    valid, msg = validate_password(password)
    if not valid:
        return False, msg
    existing = execute_query("SELECT user_id FROM users WHERE login = ?", (login,), fetch_one=True)
    if existing:
        return False, "Логин уже существует"
    existing = execute_query("SELECT user_id FROM users WHERE email = ?", (email,), fetch_one=True)
    if existing:
        return False, "Email уже существует"
    execute_query(
        "INSERT INTO users (login, password, email, full_name, role_id) VALUES (?, ?, ?, ?, 2)",
        (login, hash_password(password), email, full_name)
    )
    return True, "Регистрация успешна"

def login_user(login, password):
    user = execute_query(
        "SELECT user_id, login, password, full_name, role_id, failed_attempts, blocked_until FROM users WHERE login = ?",
        (login,), fetch_one=True
    )
    if not user:
        return False, "Неверный логин или пароль", None
    user_id, db_login, db_password, full_name, role_id, failed_attempts, blocked_until = user
    if blocked_until:
        blocked_time = datetime.fromisoformat(blocked_until)
        if datetime.now() < blocked_time:
            wait = int((blocked_time - datetime.now()).total_seconds())
            return False, f"Блокировка на {wait} сек", None
    if hash_password(password) != db_password:
        new_attempts = failed_attempts + 1
        if new_attempts >= 3:
            blocked_until = (datetime.now() + timedelta(seconds=30)).isoformat()
            execute_query("UPDATE users SET failed_attempts=?, blocked_until=? WHERE user_id=?", 
                         (new_attempts, blocked_until, user_id))
            return False, "3 ошибки. Блокировка 30 сек", None
        else:
            execute_query("UPDATE users SET failed_attempts=? WHERE user_id=?", (new_attempts, user_id))
            return False, "Неверный логин или пароль", None
    execute_query("UPDATE users SET failed_attempts=0, blocked_until=NULL WHERE user_id=?", (user_id,))
    role = execute_query("SELECT role_name FROM roles WHERE role_id=?", (role_id,), fetch_one=True)
    role_name = role[0] if role else "user"
    log_action(login, role_name, "LOGIN", "SUCCESS")
    return True, "Вход выполнен", {
        "user_id": user_id,
        "login": login,
        "full_name": full_name,
        "role": role_name
    }

def get_notes(user_id, role):
    if role == "admin":
        result = execute_query("""
            SELECT n.note_id, u.full_name, n.title, n.content, n.status, n.created_at
            FROM notes n
            JOIN users u ON n.user_id = u.user_id
            ORDER BY n.created_at DESC
        """, fetch_all=True)
        return result if result else []
    else:
        result = execute_query("""
            SELECT note_id, title, content, status, created_at
            FROM notes
            WHERE user_id = ?
            ORDER BY created_at DESC
        """, (user_id,), fetch_all=True)
        return result if result else []

def add_note(user_id, title, content):
    if not title or len(title.strip()) < 3:
        return False, "Название должно быть не менее 3 символов"
    
    execute_query(
        "INSERT INTO notes (user_id, title, content) VALUES (?, ?, ?)",
        (user_id, title.strip(), content.strip())
    )
    return True, "Заметка добавлена"

def update_note(note_id, title, content, role, user_id):
    if not title or len(title.strip()) < 3:
        return False, "Название должно быть не менее 3 символов"
    if role == "admin":
        execute_query("UPDATE notes SET title=?, content=? WHERE note_id=?", (title.strip(), content.strip(), note_id))
    else:
        execute_query("UPDATE notes SET title=?, content=? WHERE note_id=? AND user_id=?", 
                     (title.strip(), content.strip(), note_id, user_id))
    return True, "Заметка обновлена"

def delete_note(note_id, role, user_id):
    if role == "admin":
        execute_query("DELETE FROM notes WHERE note_id=?", (note_id,))
    else:
        execute_query("DELETE FROM notes WHERE note_id=? AND user_id=?", (note_id, user_id))

def export_notes_csv(user_id, role):
    os.makedirs("exports", exist_ok=True)
    filename = f"exports/notes_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    notes = get_notes(user_id, role)
    with open(filename, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        if role == "admin":
            writer.writerow(["ID", "Пользователь", "Название", "Содержание", "Статус", "Дата"])
            for n in notes:
                writer.writerow([n[0], n[1], n[2], n[3], n[4], n[5]])
        else:
            writer.writerow(["ID", "Название", "Содержание", "Статус", "Дата"])
            for n in notes:
                writer.writerow([n[0], n[1], n[2], n[3], n[4]])
    return filename

# ============== GUI КЛАССЫ ==============

class MainApp:
    def __init__(self, root, user_data):
        self.root = root
        self.user_id = user_data["user_id"]
        self.username = user_data["login"]
        self.full_name = user_data["full_name"]
        self.role = user_data["role"]
        self.root.title(f"Менеджер заметок — {self.full_name} ({self.role})")
        self.root.geometry("1000x600")
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        result = execute_query("SELECT dark_mode FROM users WHERE user_id=?", (self.user_id,), fetch_one=True)
        self.dark_mode = result[0] == 1 if result else False
        self.setup_ui()
        self.apply_theme()
        self.load_notes()
    
    def setup_ui(self):
        top = tk.Frame(self.root, bg="#2c3e50", height=70)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text=f"👋 {self.full_name}", font=("Arial", 14, "bold"), fg="white", bg="#2c3e50").pack(side="left", padx=20)
        tk.Label(top, text=f"Роль: {self.role}", font=("Arial", 10), fg="#bdc3c7", bg="#2c3e50").pack(side="left", padx=10)
        
        stats_frame = tk.Frame(self.root, bg="#ecf0f1", height=50)
        stats_frame.pack(fill="x")
        stats_frame.pack_propagate(False)
        notes_count = len(get_notes(self.user_id, self.role))
        tk.Label(stats_frame, text=f"📝 Всего заметок: {notes_count}", font=("Arial", 11), bg="#ecf0f1").pack(side="left", padx=20, pady=10)
        
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(fill="x", padx=10, pady=10)
        tk.Button(btn_frame, text="➕ Добавить", bg="#4CAF50", fg="white", command=self.add_note).pack(side="left", padx=5)
        tk.Button(btn_frame, text="✏️ Редактировать", bg="#2196F3", fg="white", command=self.edit_note).pack(side="left", padx=5)
        tk.Button(btn_frame, text="🗑️ Удалить", bg="#f44336", fg="white", command=self.delete_note).pack(side="left", padx=5)
        tk.Button(btn_frame, text="📎 Экспорт CSV", bg="#FF9800", fg="white", command=self.export_csv).pack(side="left", padx=5)
        tk.Button(btn_frame, text="🌙 Тёмная тема", bg="#9C27B0", fg="white", command=self.toggle_theme).pack(side="left", padx=5)
        tk.Button(btn_frame, text="🚪 Выйти", bg="#e74c3c", fg="white", command=self.logout).pack(side="right", padx=5)
        
        frame_tree = tk.Frame(self.root)
        frame_tree.pack(fill="both", expand=True, padx=10, pady=10)
        
        if self.role == "admin":
            columns = ("ID", "Пользователь", "Название", "Содержание", "Статус", "Дата")
        else:
            columns = ("ID", "Название", "Содержание", "Статус", "Дата")
        
        self.tree = ttk.Treeview(frame_tree, columns=columns, show="headings", height=15)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=150 if col != "Содержание" else 300)
        
        scroll = ttk.Scrollbar(frame_tree, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
    
    def apply_theme(self):
        if self.dark_mode:
            self.root.configure(bg="#2d2d2d")
            style = ttk.Style()
            style.theme_use("clam")
            style.configure("Treeview", background="#3d3d3d", foreground="white", fieldbackground="#3d3d3d")
        else:
            self.root.configure(bg="#f0f0f0")
    
    def load_notes(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        notes = get_notes(self.user_id, self.role)
        
        if self.role == "admin":
            for n in notes:
                self.tree.insert("", "end", values=(n[0], n[1], n[2][:50], n[3][:50] if n[3] else "", n[4], n[5][:16] if n[5] else ""))
        else:
            for n in notes:
                self.tree.insert("", "end", values=(n[0], n[1][:50], n[2][:50] if n[2] else "", n[3], n[4][:16] if n[4] else ""))
    
    def add_note(self):
        window = tk.Toplevel(self.root)
        window.title("Новая заметка")
        window.geometry("500x450")
        window.grab_set()
        window.transient(self.root)
        
        tk.Label(window, text="Название:", font=("Arial", 11)).pack(pady=(10,0))
        title_entry = tk.Entry(window, width=50, font=("Arial", 11))
        title_entry.pack(pady=5)
        
        tk.Label(window, text="Содержание:", font=("Arial", 11)).pack()
        content_text = tk.Text(window, width=60, height=12)
        content_text.pack(pady=5)
        
        error_label = tk.Label(window, text="", fg="red")
        error_label.pack()
        
        def save():
            title = title_entry.get().strip()
            content = content_text.get("1.0", tk.END).strip()
            
            if not title:
                error_label.config(text="Введите название заметки")
                return
            if len(title) < 3:
                error_label.config(text="Название должно быть не менее 3 символов")
                return
            
            success, msg = add_note(self.user_id, title, content)
            if success:
                log_action(self.username, self.role, "ADD_NOTE", "SUCCESS")
                window.destroy()
                self.load_notes()
                messagebox.showinfo("Успех", msg)
            else:
                error_label.config(text=msg)
        
        btn_frame = tk.Frame(window)
        btn_frame.pack(pady=15)
        tk.Button(btn_frame, text="Сохранить", bg="#4CAF50", fg="white", width=15, command=save).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Отмена", bg="#9E9E9E", fg="white", width=15, command=window.destroy).pack(side="left", padx=10)
    
    def edit_note(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Ошибка", "Выберите заметку для редактирования")
            return
        
        values = self.tree.item(selected[0])["values"]
        note_id = values[0]
        
        if self.role == "admin":
            current_title = values[2]
            current_content = values[3] if len(values) > 3 else ""
        else:
            current_title = values[1]
            current_content = values[2] if len(values) > 2 else ""
        
        window = tk.Toplevel(self.root)
        window.title("Редактировать заметку")
        window.geometry("500x450")
        window.grab_set()
        window.transient(self.root)
        
        tk.Label(window, text="Название:", font=("Arial", 11)).pack(pady=(10,0))
        title_entry = tk.Entry(window, width=50, font=("Arial", 11))
        title_entry.insert(0, current_title)
        title_entry.pack(pady=5)
        
        tk.Label(window, text="Содержание:", font=("Arial", 11)).pack()
        content_text = tk.Text(window, width=60, height=12)
        content_text.insert("1.0", current_content)
        content_text.pack(pady=5)
        
        error_label = tk.Label(window, text="", fg="red")
        error_label.pack()
        
        def save():
            title = title_entry.get().strip()
            content = content_text.get("1.0", tk.END).strip()
            
            if not title:
                error_label.config(text="Введите название заметки")
                return
            if len(title) < 3:
                error_label.config(text="Название должно быть не менее 3 символов")
                return
            
            success, msg = update_note(note_id, title, content, self.role, self.user_id)
            if success:
                log_action(self.username, self.role, "EDIT_NOTE", f"ID={note_id}")
                window.destroy()
                self.load_notes()
                messagebox.showinfo("Успех", msg)
            else:
                error_label.config(text=msg)
        
        btn_frame = tk.Frame(window)
        btn_frame.pack(pady=15)
        tk.Button(btn_frame, text="Сохранить", bg="#2196F3", fg="white", width=15, command=save).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Отмена", bg="#9E9E9E", fg="white", width=15, command=window.destroy).pack(side="left", padx=10)
    
    def delete_note(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Ошибка", "Выберите заметку для удаления")
            return
        
        values = self.tree.item(selected[0])["values"]
        note_id = values[0]
        
        if messagebox.askyesno("Подтверждение", 
                               f"Удалить заметку №{note_id}? Это действие нельзя отменить, и все ваши котики умрут от грусти"):
            delete_note(note_id, self.role, self.user_id)
            log_action(self.username, self.role, "DELETE_NOTE", f"ID={note_id}")
            self.load_notes()
            messagebox.showinfo("Успех", "Заметка удалена")
    
    def export_csv(self):
        filename = export_notes_csv(self.user_id, self.role)
        messagebox.showinfo("Экспорт", f"Экспортировано в {filename}")
        log_action(self.username, self.role, "EXPORT_CSV", "SUCCESS")
    
    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        execute_query("UPDATE users SET dark_mode=? WHERE user_id=?", (1 if self.dark_mode else 0, self.user_id))
        self.apply_theme()
        messagebox.showinfo("Тема", "Тема изменена. Перезапустите приложение для полного применения.")
    
    def logout(self):
        if messagebox.askyesno("Выход", "Вы уверены, что хотите выйти?"):
            log_action(self.username, self.role, "LOGOUT", "SUCCESS")
            self.root.destroy()
            new_root = tk.Tk()
            AuthApp(new_root)
    
    def on_closing(self):
        if messagebox.askyesno("Выход", "Вы уверены, что хотите выйти?"):
            self.root.destroy()

class AuthApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Авторизация — Менеджер заметок")
        self.root.geometry("450x550")
        self.root.resizable(False, False)
        self.show_login()
    
    def clear(self):
        for w in self.root.winfo_children():
            w.destroy()
    
    def show_login(self):
        self.clear()
        
        tk.Label(self.root, text="📝 Менеджер заметок", font=("Arial", 20, "bold")).pack(pady=25)
        tk.Label(self.root, text="Вход в систему", font=("Arial", 12)).pack()
        
        frame = tk.Frame(self.root)
        frame.pack(pady=30)
        
        tk.Label(frame, text="Логин:", font=("Arial", 11)).grid(row=0, column=0, padx=10, pady=10, sticky="e")
        self.login_entry = tk.Entry(frame, width=25, font=("Arial", 11))
        self.login_entry.grid(row=0, column=1, padx=10, pady=10)
        
        tk.Label(frame, text="Пароль:", font=("Arial", 11)).grid(row=1, column=0, padx=10, pady=10, sticky="e")
        self.pass_entry = tk.Entry(frame, width=25, font=("Arial", 11), show="*")
        self.pass_entry.grid(row=1, column=1, padx=10, pady=10)
        
        tk.Button(self.root, text="Войти", bg="#4CAF50", fg="white", width=20, font=("Arial", 11), command=self.do_login).pack(pady=10)
        tk.Button(self.root, text="Регистрация", bg="#2196F3", fg="white", width=20, font=("Arial", 11), command=self.show_register).pack()
        
        info = tk.Frame(self.root)
        info.pack(pady=30)
        tk.Label(info, text="Тестовые аккаунты:", font=("Arial", 10, "bold")).pack()
        tk.Label(info, text="admin / Admin123!", font=("Arial", 9), fg="gray").pack()
        tk.Label(info, text="user / User123!", font=("Arial", 9), fg="gray").pack()
        
        # Привязываем Enter к кнопке входа
        self.root.bind('<Return>', lambda event: self.do_login())
    
    def do_login(self):
        login = self.login_entry.get().strip()
        password = self.pass_entry.get()
        
        if not login or not password:
            messagebox.showerror("Ошибка", "Введите логин и пароль")
            return
        
        success, msg, user_data = login_user(login, password)
        
        if success:
            self.root.destroy()
            root = tk.Tk()
            MainApp(root, user_data)
        else:
            messagebox.showerror("Ошибка входа", msg)
    
    def show_register(self):
        self.clear()
        
        tk.Label(self.root, text="📝 Регистрация", font=("Arial", 18, "bold")).pack(pady=20)
        
        frame = tk.Frame(self.root)
        frame.pack(pady=20)
        
        fields = [("Логин:", "login"), ("Пароль:", "password"), ("Подтверждение:", "confirm"), 
                  ("Email:", "email"), ("ФИО:", "full_name")]
        
        self.entries = {}
        for i, (label, key) in enumerate(fields):
            tk.Label(frame, text=label, font=("Arial", 10)).grid(row=i, column=0, padx=10, pady=5, sticky="e")
            entry = tk.Entry(frame, width=25, show="*" if "пароль" in label.lower() else None)
            entry.grid(row=i, column=1, padx=10, pady=5)
            self.entries[key] = entry
        
        def do_reg():
            login = self.entries["login"].get().strip()
            password = self.entries["password"].get()
            confirm = self.entries["confirm"].get()
            email = self.entries["email"].get().strip()
            full_name = self.entries["full_name"].get().strip()
            
            if not all([login, password, confirm, email, full_name]):
                messagebox.showerror("Ошибка", "Заполните все поля")
                return
            
            if password != confirm:
                messagebox.showerror("Ошибка", "Пароли не совпадают")
                return
            
            success, msg = register_user(login, password, email, full_name)
            if success:
                messagebox.showinfo("Успех", msg + "\nТеперь войдите")
                self.show_login()
            else:
                messagebox.showerror("Ошибка", msg)
        
        tk.Button(self.root, text="Зарегистрироваться", bg="#4CAF50", fg="white", width=20, command=do_reg).pack(pady=10)
        tk.Button(self.root, text="Назад", bg="#9E9E9E", fg="white", width=20, command=self.show_login).pack()

# ============== ЗАПУСК ==============

if __name__ == "__main__":
    init_db()
    root = tk.Tk()
    app = AuthApp(root)
    root.mainloop()