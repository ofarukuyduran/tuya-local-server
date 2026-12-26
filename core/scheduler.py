"""Yerel Zamanlayıcı Modülü (Local Scheduler)

APScheduler (BackgroundScheduler) tabanlıdır. Cron bağımlılığı olmadan arka planda çalışır.
data/schedules.json yapılandırmasını izler; her tetiklemede tatil/istisna takvimini
kontrol ederek gerekiyorsa çalıştırmayı atlar ve tüm sonuçları logs.json dosyasına yazar.
"""

from datetime import datetime
import json
import logging
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from core.calendar_manager import CalendarManager
from core.ir_engine import IREngine
from core.logger import LogManager

logger = logging.getLogger(__name__)


class LocalScheduler:
    def __init__(
        self,
        data_file: Optional[str] = None,
        ir_engine: Optional[IREngine] = None,
        calendar_mgr: Optional[CalendarManager] = None,
        log_manager: Optional[LogManager] = None
    ):
        if data_file is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base_dir, "data", "schedules.json")
        self.data_file = data_file
        self.log_manager = log_manager or LogManager()
        self.ir_engine = ir_engine or IREngine(log_manager=self.log_manager)
        self.calendar_mgr = calendar_mgr or CalendarManager()
        self.scheduler = BackgroundScheduler()
        self._ensure_file()

    def _ensure_file(self) -> None:
        """Dosyanın varlığını kontrol eder, yoksa boş liste oluşturur."""
        if not os.path.exists(self.data_file):
            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def load_schedules(self) -> List[Dict[str, Any]]:
        """Kayıtlı tüm zamanlayıcıları dosyadan okur."""
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Zamanlayıcı verileri okunamadı: {e}")
            return []

    def save_schedules(self, schedules: List[Dict[str, Any]]) -> None:
        """Zamanlayıcıları dosyaya kaydeder."""
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(schedules, f, ensure_ascii=False, indent=2)

    def start(self) -> None:
        """Zamanlayıcı servisini başlatır ve kayıtlı görevleri yükler."""
        if not self.scheduler.running:
            self.scheduler.start()
            logger.info("LocalScheduler başlatıldı.")
        self.reload_all_jobs()

    def shutdown(self) -> None:
        """Zamanlayıcı servisini durdurur."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info("LocalScheduler durduruldu.")

    def reload_all_jobs(self) -> None:
        """Tüm kayıtlı görevleri zamanlayıcıya yeniden tanımlar."""
        # Mevcut tüm scheduler işlerini kaldır
        self.scheduler.remove_all_jobs()
        schedules = self.load_schedules()

        for item in schedules:
            if item.get("enabled", True):
                self._register_job(item)

    def _register_job(self, item: Dict[str, Any]) -> None:
        """Tek bir görevi APScheduler'a ekler."""
        job_id = item.get("id")
        time_str = item.get("time", "08:00")  # HH:MM
        days = item.get("days", ["mon", "tue", "wed", "thu", "fri"])  # Liste veya string

        try:
            parts = time_str.split(":")
            hour = int(parts[0])
            minute = int(parts[1]) if len(parts) > 1 else 0

            # Gün formatını düzenle
            if isinstance(days, list):
                day_of_week = ",".join(days)
            else:
                day_of_week = str(days)

            trigger = CronTrigger(
                hour=hour,
                minute=minute,
                day_of_week=day_of_week
            )

            self.scheduler.add_job(
                func=self.execute_schedule,
                trigger=trigger,
                id=job_id,
                name=item.get("name", job_id),
                args=[job_id],
                replace_existing=True,
                misfire_grace_time=300
            )
            logger.info(f"Zamanlayıcı görevi yüklendi: {item.get('name')} ({time_str}, {day_of_week})")
        except Exception as e:
            logger.error(f"Görev zamanlayıcıya eklenemedi ({item.get('id')}): {e}")

    def execute_schedule(self, schedule_id: str) -> None:
        """
        Zamanlayıcı görevi tetiklendiğinde çalışan fonksiyon.
        Tatil kontrolü yapar ve IR komutunu iletir.
        """
        schedules = self.load_schedules()
        schedule_item = None
        for s in schedules:
            if s.get("id") == schedule_id:
                schedule_item = s
                break

        if not schedule_item:
            logger.warning(f"Tetiklenen görev dosyada bulunamadı: {schedule_id}")
            return

        name = schedule_item.get("name", schedule_id)
        device_id = schedule_item.get("device_id")
        command_key = schedule_item.get("command_key")
        check_holidays = schedule_item.get("check_holidays", True)

        device = self.ir_engine.get_device(device_id)
        dev_name = device.get("name", device_id) if device else device_id
        cmd_info = device.get("commands", {}).get(command_key, {}) if device else {}
        cmd_label = cmd_info.get("label", command_key)

        # 1. Tatil / İstisna Kontrolü
        if check_holidays:
            is_hol, reason = self.calendar_mgr.is_holiday()
            if is_hol:
                msg = f"'{name}' görevi tatil takvimi nedeniyle atlandı ({reason})."
                self.log_manager.add_log(
                    status="SKIPPED_HOLIDAY",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    command_key=command_key,
                    command_label=cmd_label,
                    details={"schedule_id": schedule_id, "schedule_name": name, "reason": reason}
                )
                logger.info(msg)
                return

        # 2. IR Komutunu Gönder
        self.ir_engine.send_command(
            device_id=device_id,
            command_key=command_key,
            source=f"scheduler:{name}"
        )

    def trigger_now(self, schedule_id: str) -> Tuple[bool, str]:
        """Görevi zamanını beklemeden manuel olarak anında çalıştırır."""
        schedules = self.load_schedules()
        schedule_item = None
        for s in schedules:
            if s.get("id") == schedule_id:
                schedule_item = s
                break

        if not schedule_item:
            return False, f"Zamanlayıcı görevi bulunamadı: {schedule_id}"

        self.execute_schedule(schedule_id)
        return True, f"'{schedule_item.get('name')}' görevi başarıyla tetiklendi."

    def add_schedule(self, schedule_data: Dict[str, Any]) -> Dict[str, Any]:
        """Yeni bir zamanlayıcı görevi ekler."""
        schedules = self.load_schedules()
        
        job_id = str(uuid.uuid4())[:8]
        schedule_data["id"] = job_id
        schedule_data["created_at"] = datetime.now().isoformat()
        
        if "enabled" not in schedule_data:
            schedule_data["enabled"] = True
        if "check_holidays" not in schedule_data:
            schedule_data["check_holidays"] = True
        if "days" not in schedule_data:
            schedule_data["days"] = ["mon", "tue", "wed", "thu", "fri"]

        schedules.append(schedule_data)
        self.save_schedules(schedules)

        if schedule_data["enabled"]:
            self._register_job(schedule_data)

        return schedule_data

    def update_schedule(self, schedule_id: str, new_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Var olan bir zamanlayıcı görevini günceller."""
        schedules = self.load_schedules()
        updated_item = None

        for i, item in enumerate(schedules):
            if item.get("id") == schedule_id:
                new_data["id"] = schedule_id
                schedules[i] = new_data
                updated_item = new_data
                break

        if updated_item:
            self.save_schedules(schedules)
            self.reload_all_jobs()

        return updated_item

    def delete_schedule(self, schedule_id: str) -> bool:
        """Bir zamanlayıcı görevini siler."""
        schedules = self.load_schedules()
        new_schedules = [s for s in schedules if s.get("id") != schedule_id]

        if len(new_schedules) < len(schedules):
            self.save_schedules(new_schedules)
            try:
                self.scheduler.remove_job(schedule_id)
            except Exception:
                pass
            return True
        return False

    def toggle_schedule(self, schedule_id: str, enabled: bool) -> bool:
        """Görevi aktif veya pasif hale getirir."""
        schedules = self.load_schedules()
        found = False

        for item in schedules:
            if item.get("id") == schedule_id:
                item["enabled"] = bool(enabled)
                found = True
                break

        if found:
            self.save_schedules(schedules)
            self.reload_all_jobs()
            return True
        return False
