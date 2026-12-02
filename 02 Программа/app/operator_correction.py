def ask(pulse):
    """Collect a manual headcount and its reason in the local operator window."""
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    def heartbeat():
        pulse()
        root.after(1000, heartbeat)

    root.after(1000, heartbeat)
    try:
        reason = simpledialog.askstring("Грифон", "Причина корректировки (до 200 символов)", parent=root)
        if reason is None:
            return None
        if not 1 <= len(reason.strip()) <= 200:
            messagebox.showwarning("Грифон", "Укажите причину длиной от 1 до 200 символов.", parent=root)
            return None
        count = simpledialog.askinteger("Грифон", "Сколько человек сейчас в зоне?", minvalue=0, maxvalue=1_000_000, parent=root)
        return (count, reason) if count is not None else None
    finally:
        root.destroy()
