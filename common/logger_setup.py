import logging
import os
from datetime import datetime


def setup_logger(name: str, log_dir: str = "logs") -> logging.Logger:
    """
    יוצר Logger שמדפיס גם למסך וגם לקובץ בתוך logs/.
    name = "server" או "client" (או כל שם אחר).
    """
    # מוודאים שהתיקייה logs קיימת
    os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    # אם כבר יש handlers, לא נוסיף שוב (כדי לא לקבל כפילויות)
    if logger.handlers:
        return logger

    # שם קובץ ייחודי לפי זמן
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    file_path = os.path.join(log_dir, f"{name}_{timestamp}.log")

    # פורמט שורה בלוג
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    # כתיבה לקובץ
    file_handler = logging.FileHandler(file_path, encoding="utf-8")
    file_handler.setFormatter(fmt)

    # כתיבה למסך (Console)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger