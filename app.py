"""Tuya Local IR Otomasyon ve Zamanlama Merkezi - Ana Web Sunucusu ve REST API

Tamamen yerel ağ üzerinden, internetsiz ve bulut bağımlılığı olmadan çalışan
Flask tabanlı yönetim merkezi.
"""

from datetime import datetime
import os
import shlex
import sys
from flask import Flask, jsonify, request, render_template

from core.calendar_manager import CalendarManager
from core.ir_engine import IREngine
from core.logger import LogManager
from core.scheduler import LocalScheduler

# Dizin yolları
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

app = Flask(__name__)

# Modül örnekleri
log_manager = LogManager(data_file=os.path.join(DATA_DIR, "logs.json"))
ir_engine = IREngine(data_file=os.path.join(DATA_DIR, "devices.json"), log_manager=log_manager)
calendar_manager = CalendarManager(data_file=os.path.join(DATA_DIR, "holidays.json"))
scheduler = LocalScheduler(
    data_file=os.path.join(DATA_DIR, "schedules.json"),
    ir_engine=ir_engine,
    calendar_mgr=calendar_manager,
    log_manager=log_manager
)

# Zamanlayıcıyı başlat
scheduler.start()


# ----------------------------------------------------
# KULLANICI ARAYÜZÜ VE SAĞLIK KONTROLÜ
# ----------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    """Mobil uyumlu, offline-first tek sayfa kullanıcı arayüzü."""
    return render_template("index.html")


@app.route("/api/health", methods=["GET"])
def health_check():
    """Sistem durumu ve özet istatistikler."""
    devices = ir_engine.get_devices()
    schedules = scheduler.load_schedules()
    is_hol, hol_reason = calendar_manager.is_holiday()

    return jsonify({
        "status": "online",
        "service": "Tuya Local IR Otomasyon Merkezi",
        "server_time": datetime.now().isoformat(),
        "today_is_holiday": is_hol,
        "holiday_status": hol_reason,
        "counts": {
            "devices": len(devices),
            "schedules": len(schedules),
            "active_schedules": len([s for s in schedules if s.get("enabled", True)])
        }
    })


# ----------------------------------------------------
# CİHAZ VE KOMUT YÖNETİMİ
# ----------------------------------------------------
@app.route("/api/devices", methods=["GET"])
def get_devices():
    """Tüm kayıtlı Tuya IR cihazlarını canlı çevrimiçi/çevrimdışı durumuyla listeler."""
    return jsonify({"success": True, "devices": ir_engine.get_devices_with_status()})


@app.route("/api/devices/scan", methods=["POST"])
def scan_devices():
    """Yerel ağda UDP + TCP 6668 + ARP MAC taraması yaparak cihaz IP'lerini günceller."""
    result = ir_engine.scan_and_update_ips()
    updated = result.get("updated_count", 0)
    online = result.get("online_count", 0)
    msg = (
        f"Tarama tamamlandı: {online} cihaz çevrimiçi, {updated} cihazın IP adresi güncellendi."
    )
    return jsonify({
        "success": True,
        "message": msg,
        "updated_count": updated,
        "online_count": online,
        "open_ips": result.get("open_ips", []),
        "devices": result.get("devices", [])
    })


@app.route("/api/devices", methods=["POST"])
def add_or_update_device():
    """Yeni cihaz kaydeder veya mevcut cihazı günceller."""
    data = request.get_json(silent=True) or {}
    dev_id = data.get("id")
    name = data.get("name")
    ip = data.get("ip")
    local_key = data.get("local_key")

    if not dev_id or not ip or not local_key:
        return jsonify({"success": False, "error": "id, ip ve local_key alanları zorunludur."}), 400

    try:
        str(local_key).encode("latin1")
        str(dev_id).encode("latin1")
        str(ip).encode("latin1")
    except UnicodeEncodeError:
        return jsonify({
            "success": False,
            "error": "Local Key, Device ID veya IP alanlarında Türkçe karakter (ı, İ, ş, Ş, ğ, Ğ, vb.) kullanılamaz. Tuya anahtarları standart ASCII karakterlerden oluşmalıdır."
        }), 400

    saved = ir_engine.save_device(data)
    return jsonify({"success": True, "device": saved})


@app.route("/api/devices/<device_id>", methods=["GET"])
def get_device(device_id):
    """Tek bir cihazın ayrıntılarını ve komut listesini getirir."""
    device = ir_engine.get_device(device_id)
    if not device:
        return jsonify({"success": False, "error": "Cihaz bulunamadı."}), 404
    return jsonify({"success": True, "device": device})


@app.route("/api/devices/<device_id>", methods=["DELETE"])
def delete_device(device_id):
    """Cihazı siler."""
    deleted = ir_engine.delete_device(device_id)
    if not deleted:
        return jsonify({"success": False, "error": "Cihaz bulunamadı veya silinemedi."}), 404
    return jsonify({"success": True, "message": "Cihaz silindi."})


@app.route("/api/devices/<device_id>/commands", methods=["POST"])
def save_command(device_id):
    """Cihaza yeni özel bir IR komutu ekler veya mevcut komutu günceller."""
    data = request.get_json(silent=True) or {}
    key = data.get("key")
    label = data.get("label", key)
    code = data.get("code")

    if not key or not code:
        return jsonify({"success": False, "error": "key ve code alanları zorunludur."}), 400

    saved = ir_engine.save_command(device_id, key, label, code)
    if not saved:
        return jsonify({"success": False, "error": "Komut kaydedilemedi. Cihaz bulunamamış olabilir."}), 404

    return jsonify({"success": True, "message": f"'{label}' ({key}) komutu kaydedildi."})


@app.route("/api/devices/<device_id>/commands/<command_key>", methods=["DELETE"])
def delete_command(device_id, command_key):
    """Cihazdan komutu siler."""
    deleted = ir_engine.delete_command(device_id, command_key)
    if not deleted:
        return jsonify({"success": False, "error": "Komut silinemedi."}), 404
    return jsonify({"success": True, "message": "Komut silindi."})


# ----------------------------------------------------
# IR GÖNDERME VE ÖĞRENME
# ----------------------------------------------------
@app.route("/api/devices/<device_id>/send", methods=["POST"])
def send_command(device_id):
    """Cihaza IR komutu gönderir."""
    data = request.get_json(silent=True) or {}
    command_key = data.get("command_key")
    raw_code = data.get("raw_code")

    if not command_key and not raw_code:
        return jsonify({"success": False, "error": "command_key veya raw_code belirtilmelidir."}), 400

    success, message, details = ir_engine.send_command(
        device_id=device_id,
        command_key=command_key,
        raw_code=raw_code,
        source="manual_api"
    )

    return jsonify({
        "success": success,
        "message": message,
        "details": details
    }), 200


@app.route("/api/devices/<device_id>/learn", methods=["POST"])
def learn_command(device_id):
    """Cihazı öğrenme moduna alarak uzaktan kumanda sinyali bekler."""
    data = request.get_json(silent=True) or {}
    timeout = int(data.get("timeout", 25))

    success, message, code = ir_engine.learn_command(device_id=device_id, timeout=timeout)
    return jsonify({
        "success": success,
        "message": message,
        "code": code
    }), 200


# ----------------------------------------------------
# ZAMANLAYICI YÖNETİMİ
# ----------------------------------------------------
@app.route("/api/schedules", methods=["GET"])
def get_schedules():
    """Tüm zamanlayıcı görevlerini listeler."""
    return jsonify({"success": True, "schedules": scheduler.load_schedules()})


@app.route("/api/schedules", methods=["POST"])
def add_schedule():
    """Yeni zamanlayıcı görevi ekler."""
    data = request.get_json(silent=True) or {}
    device_id = data.get("device_id")
    command_key = data.get("command_key")
    time_str = data.get("time")

    if not device_id or not command_key or not time_str:
        return jsonify({"success": False, "error": "device_id, command_key ve time (HH:MM) alanları zorunludur."}), 400

    new_schedule = scheduler.add_schedule(data)
    return jsonify({"success": True, "schedule": new_schedule})


@app.route("/api/schedules/<schedule_id>", methods=["PUT"])
def update_schedule(schedule_id):
    """Var olan zamanlayıcı görevini günceller."""
    data = request.get_json(silent=True) or {}
    updated = scheduler.update_schedule(schedule_id, data)
    if not updated:
        return jsonify({"success": False, "error": "Zamanlayıcı bulunamadı."}), 404
    return jsonify({"success": True, "schedule": updated})


@app.route("/api/schedules/<schedule_id>", methods=["DELETE"])
def delete_schedule(schedule_id):
    """Zamanlayıcı görevini siler."""
    deleted = scheduler.delete_schedule(schedule_id)
    if not deleted:
        return jsonify({"success": False, "error": "Zamanlayıcı bulunamadı."}), 404
    return jsonify({"success": True, "message": "Zamanlayıcı görevi silindi."})


@app.route("/api/schedules/<schedule_id>/toggle", methods=["POST"])
def toggle_schedule(schedule_id):
    """Zamanlayıcı görevini aktif/pasif yapar."""
    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled", True)
    success = scheduler.toggle_schedule(schedule_id, enabled)
    if not success:
        return jsonify({"success": False, "error": "Zamanlayıcı bulunamadı."}), 404
    return jsonify({"success": True, "enabled": enabled})


@app.route("/api/schedules/<schedule_id>/run", methods=["POST"])
def run_schedule_now(schedule_id):
    """Zamanlayıcı görevini anında test amaçlı çalıştırır."""
    success, message = scheduler.trigger_now(schedule_id)
    return jsonify({"success": success, "message": message}), (200 if success else 400)


# ----------------------------------------------------
# TATİL VE İSTİSNA TAKVİMİ
# ----------------------------------------------------
@app.route("/api/holidays", methods=["GET"])
def get_holidays_config():
    """Tatil yapılandırmasını ve şablonlarını getirir."""
    return jsonify({"success": True, "config": calendar_manager.load_data()})


@app.route("/api/holidays/toggle-global", methods=["POST"])
def toggle_global_holidays():
    """Genel tatil filtresini açar veya kapatır."""
    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled", True)
    updated = calendar_manager.toggle_global(enabled)
    return jsonify({"success": True, "config": updated})


@app.route("/api/holidays/toggle-weekends", methods=["POST"])
def toggle_weekend_holidays():
    """Hafta sonlarının tatil sayılıp sayılmayacağını değiştirir."""
    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled", True)
    updated = calendar_manager.toggle_weekends(enabled)
    return jsonify({"success": True, "config": updated})


@app.route("/api/holidays/toggle-preset", methods=["POST"])
def toggle_preset():
    """Belirli bir hazır şablonu (örn: MEB takvimi) açar/kapatır."""
    data = request.get_json(silent=True) or {}
    preset_key = data.get("preset_key")
    enable = data.get("enable", True)

    if not preset_key:
        return jsonify({"success": False, "error": "preset_key belirtilmelidir."}), 400

    updated = calendar_manager.toggle_preset(preset_key, enable)
    return jsonify({"success": True, "config": updated})


@app.route("/api/holidays/presets", methods=["POST"])
def import_preset():
    """Yeni bir tatil şablonu (JSON) sisteme yükler."""
    data = request.get_json(silent=True) or {}
    key = data.get("key")
    name = data.get("name")
    description = data.get("description", "")
    ranges = data.get("ranges", [])

    if not key or not name or not ranges:
        return jsonify({"success": False, "error": "key, name ve ranges alanları zorunludur."}), 400

    if not isinstance(ranges, list) or len(ranges) == 0:
        return jsonify({"success": False, "error": "ranges en az bir tatil aralığı içeren liste olmalıdır."}), 400

    try:
        preset_data = calendar_manager.add_preset(
            preset_key=key,
            name=name,
            description=description,
            ranges=ranges,
            auto_activate=True
        )
        return jsonify({"success": True, "message": f"'{name}' şablonu başarıyla yüklendi ve etkinleştirildi.", "preset": preset_data})
    except Exception as e:
        return jsonify({"success": False, "error": f"Şablon kayıt hatası: {str(e)}"}), 400


@app.route("/api/holidays/presets/<preset_key>", methods=["DELETE"])
def delete_preset(preset_key):
    """Kullanıcının yüklediği bir şablonu siler."""
    deleted = calendar_manager.delete_preset(preset_key)
    if not deleted:
        return jsonify({"success": False, "error": "Şablon bulunamadı veya silinemedi."}), 404
    return jsonify({"success": True, "message": "Şablon silindi."})


@app.route("/api/holidays/sample-template", methods=["GET"])
def get_sample_template():
    """Kullanıcı için örnek şablon JSON verisini döndürür."""
    sample_path = os.path.join(DATA_DIR, "sample_template.json")
    if os.path.exists(sample_path):
        import json
        with open(sample_path, "r", encoding="utf-8") as f:
            sample_data = json.load(f)
        return jsonify({"success": True, "sample": sample_data})
    return jsonify({"success": False, "error": "Örnek şablon bulunamadı."}), 404


@app.route("/api/holidays/custom", methods=["POST"])
def add_custom_holiday():
    """Kullanıcı tanımlı özel tatil aralığı ekler."""
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    start = data.get("start")
    end = data.get("end")

    if not name or not start or not end:
        return jsonify({"success": False, "error": "name, start ve end (YYYY-MM-DD) alanları zorunludur."}), 400

    try:
        item = calendar_manager.add_custom_holiday(name, start, end)
        return jsonify({"success": True, "holiday": item})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"success": False, "error": f"Tarih format hatası: {e}"}), 400


@app.route("/api/holidays/custom/<holiday_id>", methods=["PUT"])
def update_custom_holiday(holiday_id):
    """Kullanıcı tanımlı mevcut bir tatili günceller."""
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    start = data.get("start")
    end = data.get("end")

    if not name or not start or not end:
        return jsonify({"success": False, "error": "name, start ve end (YYYY-MM-DD) alanları zorunludur."}), 400

    try:
        updated = calendar_manager.update_custom_holiday(holiday_id, name, start, end)
        if not updated:
            return jsonify({"success": False, "error": "Tatil bulunamadı."}), 404
        return jsonify({"success": True, "holiday": updated})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"success": False, "error": f"Güncelleme hatası: {e}"}), 400


@app.route("/api/holidays/custom/<holiday_id>", methods=["DELETE"])
def delete_custom_holiday(holiday_id):
    """Kullanıcı tanımlı tatili siler."""
    deleted = calendar_manager.delete_custom_holiday(holiday_id)
    if not deleted:
        return jsonify({"success": False, "error": "Tatil bulunamadı."}), 404
    return jsonify({"success": True, "message": "Özel tatil silindi."})


@app.route("/api/holidays/check", methods=["GET"])
def check_holiday():
    """Belirtilen tarihin (veya bugünün) tatil olup olmadığını kontrol eder."""
    date_str = request.args.get("date")
    is_hol, reason = calendar_manager.is_holiday(date_str)
    return jsonify({
        "success": True,
        "date": date_str or datetime.now().strftime("%Y-%m-%d"),
        "is_holiday": is_hol,
        "reason": reason
    })


# ----------------------------------------------------
# GÜNLÜK KAYITLARI (LOGS)
# ----------------------------------------------------
@app.route("/api/logs", methods=["GET"])
def get_logs():
    """Sistem günlük kayıtlarını listeler."""
    limit = int(request.args.get("limit", 100))
    status_filter = request.args.get("status")
    logs = log_manager.get_logs(limit=limit, status_filter=status_filter)
    return jsonify({"success": True, "logs": logs, "count": len(logs)})


@app.route("/api/logs", methods=["DELETE"])
def clear_logs():
    """Tüm log kayıtlarını temizler."""
    log_manager.clear_logs()
    return jsonify({"success": True, "message": "Tüm loglar temizlendi."})


# ----------------------------------------------------
# SİSTEM VE TERMİNAL YÖNETİMİ (LUBUNTU SERVER)
# ----------------------------------------------------
import subprocess
import threading
import time
import sys

# Terminal için geçerli çalışma dizini (oturum süresince korunur)
terminal_cwd = os.path.expanduser("~")


@app.route("/api/system/info", methods=["GET"])
def get_system_info():
    """Terminal ve sistem genel durum bilgilerini döner."""
    global terminal_cwd
    try:
        hostname = os.uname().nodename
    except Exception:
        hostname = "lubuntu"

    return jsonify({
        "success": True,
        "cwd": terminal_cwd,
        "user": os.getenv("USER", "nahita"),
        "hostname": hostname
    })


@app.route("/api/system/terminal", methods=["POST"])
def execute_terminal():
    """Web terminalinden gelen bash komutunu çalıştırır."""
    global terminal_cwd
    data = request.get_json(silent=True) or {}
    command = data.get("command", "").strip()

    if not command:
        return jsonify({"success": False, "error": "Komut boş olamaz."}), 400

    start_time = time.time()

    # 'cd' komutunu özel olarak algıla ve dizin durumunu güncelle
    if command == "cd" or command.startswith("cd "):
        target = command[2:].strip()
        if not target:
            target = os.path.expanduser("~")
        else:
            target = os.path.expanduser(target)
            if not os.path.isabs(target):
                target = os.path.normpath(os.path.join(terminal_cwd, target))

        if os.path.isdir(target):
            terminal_cwd = target
            duration = round(time.time() - start_time, 3)
            return jsonify({
                "success": True,
                "command": command,
                "stdout": "",
                "stderr": "",
                "exit_code": 0,
                "cwd": terminal_cwd,
                "duration": duration
            })
        else:
            duration = round(time.time() - start_time, 3)
            return jsonify({
                "success": False,
                "command": command,
                "stdout": "",
                "stderr": f"bash: cd: {target}: Böyle bir dizin veya klasör yok\n",
                "exit_code": 1,
                "cwd": terminal_cwd,
                "duration": duration
            })

    try:
        proc = subprocess.run(
            command,
            shell=True,
            executable="/bin/bash",
            cwd=terminal_cwd,
            capture_output=True,
            text=True,
            timeout=15
        )
        duration = round(time.time() - start_time, 3)
        return jsonify({
            "success": proc.returncode == 0,
            "command": command,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "exit_code": proc.returncode,
            "cwd": terminal_cwd,
            "duration": duration
        })
    except subprocess.TimeoutExpired:
        return jsonify({
            "success": False,
            "command": command,
            "stdout": "",
            "stderr": "Zaman Aşımı (Timeout): Komut 15 saniyeden uzun sürdüğü için güvenlik amacıyla durduruldu.\n",
            "exit_code": 124,
            "cwd": terminal_cwd,
            "duration": 15.0
        })
    except Exception as e:
        duration = round(time.time() - start_time, 3)
        return jsonify({
            "success": False,
            "command": command,
            "stdout": "",
            "stderr": f"Yürütme hatası: {str(e)}\n",
            "exit_code": 1,
            "cwd": terminal_cwd,
            "duration": duration
        })


@app.route("/api/system/power", methods=["POST"])
def handle_system_power():
    """Lubuntu sunucusunu yeniden başlatma, kapatma veya servisi tazeleme."""
    data = request.get_json(silent=True) or {}
    action = data.get("action", "").strip().lower()

    if action not in ["reboot", "shutdown", "restart_service"]:
        return jsonify({"success": False, "error": "Geçersiz işlem parametresi."}), 400

    def delayed_power_task(act):
        time.sleep(2.5)
        if act == "reboot":
            try:
                subprocess.run(["systemctl", "reboot"], check=True)
            except Exception:
                try:
                    subprocess.run(["sudo", "reboot"], check=True)
                except Exception:
                    subprocess.run(["shutdown", "-r", "now"])
        elif act == "shutdown":
            try:
                subprocess.run(["systemctl", "poweroff"], check=True)
            except Exception:
                try:
                    subprocess.run(["sudo", "poweroff"], check=True)
                except Exception:
                    subprocess.run(["shutdown", "-h", "now"])
        elif act == "restart_service":
            app_script = os.path.abspath(__file__)
            py_bin = shlex.quote(sys.executable)
            script_path = shlex.quote(app_script)
            cmd = f"sleep 1.2 && {py_bin} {script_path}"
            subprocess.Popen(cmd, shell=True, close_fds=True, start_new_session=True)
            time.sleep(0.2)
            os._exit(0)

    threading.Thread(target=delayed_power_task, args=(action,), daemon=True).start()

    messages = {
        "reboot": "Lubuntu sunucusu yeniden başlatılıyor... Bağlantı kısa süre içinde kesilecektir.",
        "shutdown": "Lubuntu sunucusu kapatılıyor... Güç birazdan tamamen kesilecektir.",
        "restart_service": "Tuya Local IR servisi yeniden başlatılıyor... 3-5 saniye sonra sayfayı yenileyiniz."
    }

    log_manager.add_log(
        status="WARNING",
        message=f"Sunucu Güç İşlemi: {action.upper()}",
        details={"action": action}
    )

    return jsonify({
        "success": True,
        "action": action,
        "message": messages.get(action, "İşlem başarıyla tetiklendi.")
    })


if __name__ == "__main__":
    # Yerel ağda erişim için 0.0.0.0
    app.run(host="0.0.0.0", port=5000, debug=False)
