"""Tatil ve İstisna Takvimi Yöneticisi

MEB Akademik Takvimi, Türkiye Resmi Tatilleri ve Kullanıcı Tanımlı Özel Tarih
aralıklarını yönetir; zamanlayıcıların tatil günlerinde çalışıp çalışmayacağını denetler.
"""

from datetime import date, datetime
import json
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple


class CalendarManager:
    def __init__(self, data_file: Optional[str] = None):
        if data_file is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base_dir, "data", "holidays.json")
        self.data_file = data_file
        self._ensure_file()

    def _ensure_file(self) -> None:
        """Dosyanın varlığını kontrol eder, yoksa varsayılan yapıyı oluşturur."""
        if not os.path.exists(self.data_file):
            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            default_data = {
                "enabled": True,
                "active_presets": ["meb_2026_2027", "tr_resmi_tatiller_2026_2027"],
                "custom_holidays": [],
                "presets": {}
            }
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(default_data, f, ensure_ascii=False, indent=2)

    def load_data(self) -> Dict[str, Any]:
        """Yapılandırma dosyasını yükler."""
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {
                "enabled": True,
                "active_presets": [],
                "custom_holidays": [],
                "presets": {}
            }

    def save_data(self, data: Dict[str, Any]) -> None:
        """Yapılandırma dosyasını kaydeder."""
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def is_holiday(self, check_date: Optional[Any] = None) -> Tuple[bool, str]:
        """
        Belirtilen tarihin tatil olup olmadığını kontrol eder.
        
        Args:
            check_date: datetime.date veya "YYYY-MM-DD" formatında string. None ise bugünün tarihi kullanılır.
            
        Returns:
            (is_holiday: bool, reason: str)
        """
        data = self.load_data()
        if not data.get("enabled", True):
            return False, "Tatil filtresi genel olarak devre dışı"

        # Tarihi dönüştür
        if check_date is None:
            target_date = date.today()
        elif isinstance(check_date, str):
            target_date = datetime.strptime(check_date, "%Y-%m-%d").date()
        elif isinstance(check_date, datetime):
            target_date = check_date.date()
        elif isinstance(check_date, date):
            target_date = check_date
        else:
            return False, "Geçersiz tarih formatı"

        # 1. Hafta Sonu Kontrolü (Cumartesi ve Pazar)
        include_weekends = data.get("include_weekends", True)
        if include_weekends:
            weekday = target_date.weekday()  # 0: Pazartesi, ..., 5: Cumartesi, 6: Pazar
            if weekday == 5:
                return True, "Hafta Sonu Tatili (Cumartesi)"
            elif weekday == 6:
                return True, "Hafta Sonu Tatili (Pazar)"

        # 2. Kullanıcı tanımlı özel tatiller kontrolü
        for item in data.get("custom_holidays", []):
            try:
                start = datetime.strptime(item["start"], "%Y-%m-%d").date()
                end = datetime.strptime(item["end"], "%Y-%m-%d").date()
                if start <= target_date <= end:
                    return True, f"Özel Tatil: {item.get('name', 'İstisna Günü')}"
            except Exception:
                continue

        # 3. Aktif şablonlar kontrolü
        active_presets = set(data.get("active_presets", []))
        presets = data.get("presets", {})

        for preset_key in active_presets:
            preset = presets.get(preset_key)
            if not preset:
                continue
            for r in preset.get("ranges", []):
                try:
                    start = datetime.strptime(r["start"], "%Y-%m-%d").date()
                    end = datetime.strptime(r["end"], "%Y-%m-%d").date()
                    if start <= target_date <= end:
                        return True, f"{preset.get('name', 'Şablon')}: {r.get('name', 'Tatil')}"
                except Exception:
                    continue

        return False, "Normal çalışma günü"

    def toggle_global(self, enabled: bool) -> Dict[str, Any]:
        """Tatil filtresini genel olarak açar/kapatır."""
        data = self.load_data()
        data["enabled"] = bool(enabled)
        self.save_data(data)
        return data

    def toggle_weekends(self, enabled: bool) -> Dict[str, Any]:
        """Hafta sonlarının (Cumartesi/Pazar) tatil sayılıp sayılmayacağını belirler."""
        data = self.load_data()
        data["include_weekends"] = bool(enabled)
        self.save_data(data)
        return data

    def toggle_preset(self, preset_key: str, enable: bool) -> Dict[str, Any]:
        """Belirli bir şablonu aktif veya pasif yapar."""
        data = self.load_data()
        active = set(data.get("active_presets", []))
        if enable:
            active.add(preset_key)
        else:
            active.discard(preset_key)
        data["active_presets"] = list(active)
        self.save_data(data)
        return data

    def add_preset(
        self,
        preset_key: str,
        name: str,
        description: str,
        ranges: List[Dict[str, str]],
        auto_activate: bool = True
    ) -> Dict[str, Any]:
        """
        Sisteme yeni bir hazır şablon ekler / içe aktarır.
        """
        data = self.load_data()
        if "presets" not in data:
            data["presets"] = {}

        # Tarih formatlarını doğrula
        clean_ranges = []
        for r in ranges:
            r_name = r.get("name", "Tatil Aralığı").strip()
            start = r.get("start", "").strip()
            end = r.get("end", "").strip()
            datetime.strptime(start, "%Y-%m-%d")
            datetime.strptime(end, "%Y-%m-%d")
            clean_ranges.append({"name": r_name, "start": start, "end": end})

        preset_data = {
            "name": name.strip(),
            "description": description.strip(),
            "ranges": clean_ranges,
            "custom_imported": True,
            "created_at": datetime.now().isoformat()
        }

        data["presets"][preset_key] = preset_data

        if auto_activate:
            active = set(data.get("active_presets", []))
            active.add(preset_key)
            data["active_presets"] = list(active)

        self.save_data(data)
        return preset_data

    def delete_preset(self, preset_key: str) -> bool:
        """Kullanıcının yüklediği bir şablonu siler."""
        data = self.load_data()
        if "presets" in data and preset_key in data["presets"]:
            del data["presets"][preset_key]
            active = set(data.get("active_presets", []))
            active.discard(preset_key)
            data["active_presets"] = list(active)
            self.save_data(data)
            return True
        return False

    def add_custom_holiday(self, name: str, start: str, end: str) -> Dict[str, Any]:
        """
        Kullanıcı tanımlı özel bir tatil aralığı ekler.
        Tarihler 'YYYY-MM-DD' formatında olmalı ve bitiş tarihi başlangıçtan önce olamaz.
        """
        # Tarih doğrulaması
        start_dt = datetime.strptime(start, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end, "%Y-%m-%d").date()

        if end_dt < start_dt:
            raise ValueError("Bitiş tarihi başlangıç tarihinden önce olamaz.")

        data = self.load_data()
        holiday_item = {
            "id": str(uuid.uuid4())[:8],
            "name": name.strip(),
            "start": start,
            "end": end,
            "created_at": datetime.now().isoformat()
        }
        if "custom_holidays" not in data:
            data["custom_holidays"] = []
        data["custom_holidays"].append(holiday_item)
        self.save_data(data)
        return holiday_item

    def update_custom_holiday(self, holiday_id: str, name: str, start: str, end: str) -> Optional[Dict[str, Any]]:
        """Kullanıcı tanımlı mevcut bir tatili günceller."""
        start_dt = datetime.strptime(start, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end, "%Y-%m-%d").date()

        if end_dt < start_dt:
            raise ValueError("Bitiş tarihi başlangıç tarihinden önce olamaz.")

        data = self.load_data()
        updated_item = None
        for item in data.get("custom_holidays", []):
            if item.get("id") == holiday_id:
                item["name"] = name.strip()
                item["start"] = start
                item["end"] = end
                item["updated_at"] = datetime.now().isoformat()
                updated_item = item
                break

        if updated_item:
            self.save_data(data)
        return updated_item

    def delete_custom_holiday(self, holiday_id: str) -> bool:
        """Kullanıcı tanımlı tatili siler."""
        data = self.load_data()
        initial_len = len(data.get("custom_holidays", []))
        data["custom_holidays"] = [
            h for h in data.get("custom_holidays", []) if h.get("id") != holiday_id
        ]
        if len(data["custom_holidays"]) < initial_len:
            self.save_data(data)
            return True
        return False
