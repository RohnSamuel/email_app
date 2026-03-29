import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import smtplib
import imaplib
import email
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import decode_header
import threading

# ── Configuration ────────────────────────────────────────────────────────────
# Fill these in with your email credentials.
# For Gmail: enable 2FA and create an App Password at
# https://myaccount.google.com/apppasswords
CONFIG = {
    "email":         "you@gmail.com",
    "password":      "your_app_password",
    "imap_server":   "imap.gmail.com",
    "imap_port":     993,
    "smtp_server":   "smtp.gmail.com",
    "smtp_port":     587,
}

# ── Helpers ───────────────────────────────────────────────────────────────────

def decode_str(value):
    """Decode an encoded email header string."""
    parts = decode_header(value or "")
    result = []
    for part, enc in parts:
        if isinstance(part, bytes):
            result.append(part.decode(enc or "utf-8", errors="replace"))
        else:
            result.append(part)
    return "".join(result)


def fetch_emails(limit=20):
    """Connect via IMAP and return a list of (uid, subject, sender, body) tuples."""
    try:
        mail = imaplib.IMAP4_SSL(CONFIG["imap_server"], CONFIG["imap_port"])
        mail.login(CONFIG["email"], CONFIG["password"])
        mail.select("INBOX")

        _, data = mail.search(None, "ALL")
        uids = data[0].split()
        uids = uids[-limit:][::-1]   # most recent first

        messages = []
        for uid in uids:
            _, msg_data = mail.fetch(uid, "(RFC822)")
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)

            subject = decode_str(msg.get("Subject", "(no subject)"))
            sender  = decode_str(msg.get("From", "Unknown"))
            body    = ""

            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                        break
            else:
                body = msg.get_payload(decode=True).decode("utf-8", errors="replace")

            messages.append((uid.decode(), subject, sender, body))

        mail.logout()
        return messages

    except Exception as e:
        return [("0", f"Error: {e}", "", "")]


def send_email(to_addr, subject, body):
    """Send an email via SMTP."""
    msg = MIMEMultipart()
    msg["From"]    = CONFIG["email"]
    msg["To"]      = to_addr
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(CONFIG["smtp_server"], CONFIG["smtp_port"]) as server:
        server.ehlo()
        server.starttls()
        server.login(CONFIG["email"], CONFIG["password"])
        server.send_message(msg)


# ── Compose Window ────────────────────────────────────────────────────────────

class ComposeWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("New Message")
        self.geometry("560x420")
        self.resizable(True, True)
        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 4}

        tk.Label(self, text="To:").grid(row=0, column=0, sticky="w", **pad)
        self.to_var = tk.StringVar()
        tk.Entry(self, textvariable=self.to_var, width=50).grid(row=0, column=1, sticky="ew", **pad)

        tk.Label(self, text="Subject:").grid(row=1, column=0, sticky="w", **pad)
        self.subj_var = tk.StringVar()
        tk.Entry(self, textvariable=self.subj_var, width=50).grid(row=1, column=1, sticky="ew", **pad)

        tk.Label(self, text="Body:").grid(row=2, column=0, sticky="nw", padx=10, pady=4)
        self.body_text = scrolledtext.ScrolledText(self, wrap=tk.WORD, height=14)
        self.body_text.grid(row=2, column=1, sticky="nsew", **pad)

        self.send_btn = tk.Button(self, text="Send", command=self._send, width=12)
        self.send_btn.grid(row=3, column=1, sticky="e", **pad)

        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)

    def _send(self):
        to      = self.to_var.get().strip()
        subject = self.subj_var.get().strip()
        body    = self.body_text.get("1.0", tk.END).strip()

        if not to or not subject:
            messagebox.showwarning("Missing fields", "To and Subject are required.")
            return

        self.send_btn.config(state="disabled", text="Sending…")
        self.update_idletasks()

        def do_send():
            try:
                send_email(to, subject, body)
                self.after(0, lambda: messagebox.showinfo("Sent", "Email sent successfully!"))
                self.after(0, self.destroy)
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("Error", str(e)))
                self.after(0, lambda: self.send_btn.config(state="normal", text="Send"))

        threading.Thread(target=do_send, daemon=True).start()


# ── Main Application ──────────────────────────────────────────────────────────

class EmailApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Python Email Client")
        self.geometry("900x580")
        self.minsize(700, 400)
        self.emails = []
        self._build_ui()
        self._load_inbox()

    # ── UI Layout ────────────────────────────────────────────────────────────

    def _build_ui(self):
        # ── Toolbar ──
        toolbar = tk.Frame(self, bd=1, relief=tk.FLAT)
        toolbar.pack(side=tk.TOP, fill=tk.X)

        tk.Button(toolbar, text="⟳  Refresh", command=self._load_inbox).pack(side=tk.LEFT, padx=6, pady=4)
        tk.Button(toolbar, text="✉  Compose", command=self._compose).pack(side=tk.LEFT, padx=2, pady=4)
        self.status_var = tk.StringVar(value="Ready")
        tk.Label(toolbar, textvariable=self.status_var, anchor="e").pack(side=tk.RIGHT, padx=10)

        # ── Paned layout: email list | reading pane ──
        paned = tk.PanedWindow(self, orient=tk.HORIZONTAL, sashwidth=5)
        paned.pack(fill=tk.BOTH, expand=True)

        # Left: inbox list
        left_frame = tk.Frame(paned)
        paned.add(left_frame, minsize=260)

        cols = ("subject", "from")
        self.tree = ttk.Treeview(left_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("subject", text="Subject")
        self.tree.heading("from",    text="From")
        self.tree.column("subject", width=200)
        self.tree.column("from",    width=140)

        scroll_y = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Right: reading pane
        right_frame = tk.Frame(paned)
        paned.add(right_frame, minsize=300)

        self.header_label = tk.Label(right_frame, text="", anchor="w", justify=tk.LEFT,
                                     wraplength=400, font=("TkDefaultFont", 10, "bold"))
        self.header_label.pack(fill=tk.X, padx=10, pady=(10, 2))

        self.sender_label = tk.Label(right_frame, text="", anchor="w", justify=tk.LEFT,
                                     wraplength=400, fg="gray")
        self.sender_label.pack(fill=tk.X, padx=10, pady=(0, 6))

        ttk.Separator(right_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=10)

        self.body_text = scrolledtext.ScrolledText(right_frame, wrap=tk.WORD, state=tk.DISABLED,
                                                   relief=tk.FLAT)
        self.body_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

    # ── Actions ──────────────────────────────────────────────────────────────

    def _compose(self):
        ComposeWindow(self)

    def _load_inbox(self):
        self.status_var.set("Loading inbox…")
        self.tree.delete(*self.tree.get_children())
        self._clear_reading_pane()

        def do_fetch():
            messages = fetch_emails(limit=30)
            self.emails = messages
            self.after(0, self._populate_list)

        threading.Thread(target=do_fetch, daemon=True).start()

    def _populate_list(self):
        for uid, subject, sender, body in self.emails:
            if not uid.startswith("0"):        # skip error sentinel
                self.tree.insert("", tk.END, iid=uid,
                                 values=(subject[:60], sender[:40]))
        count = len([e for e in self.emails if not e[0].startswith("0")])
        self.status_var.set(f"{count} messages loaded")

        # show first error if any
        errors = [e for e in self.emails if e[0].startswith("0")]
        if errors:
            messagebox.showerror("Connection error", errors[0][1])

    def _on_select(self, _event):
        selected = self.tree.focus()
        if not selected:
            return
        match = next((e for e in self.emails if e[0] == selected), None)
        if not match:
            return
        uid, subject, sender, body = match
        self.header_label.config(text=subject)
        self.sender_label.config(text=f"From: {sender}")
        self.body_text.config(state=tk.NORMAL)
        self.body_text.delete("1.0", tk.END)
        self.body_text.insert(tk.END, body)
        self.body_text.config(state=tk.DISABLED)

    def _clear_reading_pane(self):
        self.header_label.config(text="")
        self.sender_label.config(text="")
        self.body_text.config(state=tk.NORMAL)
        self.body_text.delete("1.0", tk.END)
        self.body_text.config(state=tk.DISABLED)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = EmailApp()
    app.mainloop()
