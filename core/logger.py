"""Tuya Local IR Olay Günlüğü Yöneticisi

Tüm tetikleme sonuçlarını (başarılı, hata, tatil nedeniyle atlandı vb.)
zaman damgalı olarak data/logs.json dosyasına kaydeder.
"""

from datetime import datetime
import json
import os
import uuid
from typing import Any, Dict, List, Optional


class LogManager:
    def __init__(self, data_file: Optional[str] = None, max_entries: int = 1000):
        if data_file is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base_dir, "data", "logs.json")
        self.data_file = data_file
        self.max_entries = max_entries
        self._ensure_file()

    def _ensure_file(self) -> None:
        """Dosyanın varlığını kontrol eder, yoksa boş liste oluşturur."""
        if not os.path.exists(self.data_file):
            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def get_logs(self, limit: int = 100, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Günlük kayıtlarını tersten (en yeni ilk) sıralı döner."""
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = []

        if status_filter:
            logs = [l for l in logs if l.get("status") == status_filter]

        logs.reverse()
        return logs[:limit]

    def add_log(
        self,
        status: str,
        message: str,
        device_id: Optional[str] = None,
        device_name: Optional[str] = None,
        command_key: Optional[str] = None,
        command_label: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Yeni bir log kaydı ekler.
        
        status değerleri: SUCCESS, ERROR, SKIPPED_HOLIDAY, INFO
        """
        log_entry = {
            "id": str(uuid.uuid4())[:8],
            "timestamp": datetime.now().isoformat(),
            "status": status,
            "message": message,
            "device_id": device_id,
            "device_name": device_name,
            "command_key": command_key,
            "command_label": command_label,
            "details": details or {}
        }

        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = []

        logs.append(log_entry)

        # Log dosyasının aşırı büyümesini engelle
        if len(logs) > self.max_entries:
            logs = logs[-self.max_entries:]

        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(logs, f, ensure_ascii=False, indent=2)

        return log_entry

    def clear_logs(self) -> None:
        """Tüm günlükleri temizler."""
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False, indent=2)
