"""Tuya IR Motoru (IR Engine)

tinytuya.Contrib.IRRemoteControlDevice (version=3.5, control_type=1) kullanarak
Tuya S16 ve benzeri IR vericilerle yerel ağ üzerinden iletişim kurar.
Status (Err 900) kontrolü yapmadan doğrudan send_button ve receive_button çalıştırır.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import logging
import os
import select
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
import tinytuya
import tinytuya.Contrib

from core.logger import LogManager

logger = logging.getLogger(__name__)


class IREngine:
    def __init__(self, data_file: Optional[str] = None, log_manager: Optional[LogManager] = None):
        if data_file is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base_dir, "data", "devices.json")
        self.data_file = data_file
        self.logger = log_manager or LogManager()
        self._ensure_file()

    def _ensure_file(self) -> None:
        """Dosyanın varlığını kontrol eder, yoksa boş liste oluşturur."""
        if not os.path.exists(self.data_file):
            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def get_devices(self) -> List[Dict[str, Any]]:
        """Kayıtlı tüm cihazları getirir."""
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Cihaz verileri okunamadı: {e}")
            return []

    def get_device(self, device_id: str) -> Optional[Dict[str, Any]]:
        """Belirtilen ID'ye sahip cihazı getirir."""
        devices = self.get_devices()
        for dev in devices:
            if dev.get("id") == device_id:
                return dev
        return None

    @staticmethod
    def _tcp_ping(ip: str, port: int = 6668, timeout: float = 0.6) -> bool:
        """Tuya cihazının yerel ağda 6668 portundan erişilebilir olup olmadığını kontrol eder."""
        if not ip:
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s_test:
                s_test.settimeout(timeout)
                return s_test.connect_ex((ip, port)) == 0
        except Exception:
            return False

    @staticmethod
    def _normalize_mac(mac: Optional[str]) -> str:
        """MAC adresini küçük harf 'aa:bb:cc:dd:ee:ff' biçimine normalize eder."""
        if not mac:
            return ""
        cleaned = str(mac).strip().lower().replace("-", ":")
        if cleaned in ("", "00:00:00:00:00:00"):
            return ""
        return cleaned

    @classmethod
    def _read_arp_table(cls) -> Dict[str, str]:
        """Linux /proc/net/arp tablosundan {ip: mac} sözlüğünü okur."""
        arp_map: Dict[str, str] = {}
        try:
            with open("/proc/net/arp", "r", encoding="utf-8") as f:
                lines = f.readlines()[1:]
            for line in lines:
                parts = line.split()
                if len(parts) >= 4:
                    ip_addr = parts[0].strip()
                    flags = parts[2].strip()
                    mac_addr = cls._normalize_mac(parts[3])
                    if ip_addr and mac_addr and flags != "0x0":
                        arp_map[ip_addr] = mac_addr
        except Exception:
            pass
        return arp_map

    @classmethod
    def _get_mac_for_ip(cls, ip: str) -> str:
        """Verilen IP adresinin ARP tablosundaki MAC adresini döndürür."""
        return cls._read_arp_table().get(ip.strip(), "")

    @classmethod
    def _find_ip_by_mac_via_arp(cls, mac: str) -> Optional[str]:
        """ARP tablosunda verilen MAC adresine karşılık gelen güncel IP adresini bulur."""
        target = cls._normalize_mac(mac)
        if not target:
            return None
        for ip_addr, mac_addr in cls._read_arp_table().items():
            if mac_addr == target:
                return ip_addr
        return None

    @classmethod
    def _get_local_subnets(cls, fallback_ips: Optional[List[str]] = None) -> List[str]:
        """Yerel ağdaki /24 alt ağ öneklerini (örn: '192.168.1') belirler."""
        prefixes = set()
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("192.168.1.1", 80))
                local_ip = s.getsockname()[0]
                if local_ip and "." in local_ip and not local_ip.startswith("127."):
                    prefixes.add(".".join(local_ip.split(".")[:3]))
            finally:
                s.close()
        except Exception:
            pass
        for ip in (fallback_ips or []):
            parts = str(ip).strip().split(".")
            if len(parts) == 4:
                prefixes.add(".".join(parts[:3]))
        return sorted(prefixes)

    @classmethod
    def _probe_subnet_6668(cls, prefixes: List[str], timeout: float = 0.35) -> List[str]:
        """Verilen /24 alt ağlarında 6668 portu açık olan tüm IP'leri paralel tarar."""
        candidates = [f"{p}.{host}" for p in prefixes for host in range(1, 255)]
        if not candidates:
            return []
        open_ips: List[str] = []

        def _check(target_ip: str) -> Optional[str]:
            return target_ip if cls._tcp_ping(target_ip, 6668, timeout=timeout) else None

        with ThreadPoolExecutor(max_workers=64) as pool:
            for res in pool.map(_check, candidates):
                if res:
                    open_ips.append(res)
        return open_ips

    def _update_device_network_info(self, device: Dict[str, Any], new_ip: str, new_mac: str = "") -> None:
        """Cihazın IP ve/veya MAC bilgisi değiştiyse devices.json dosyasına kaydeder."""
        changed = False
        if new_ip and device.get("ip") != new_ip:
            device["ip"] = new_ip
            changed = True
        norm_mac = self._normalize_mac(new_mac) or self._get_mac_for_ip(new_ip)
        if norm_mac and self._normalize_mac(device.get("mac")) != norm_mac:
            device["mac"] = norm_mac
            changed = True
        if changed:
            self.save_device(device)

    def check_device_online(self, device: Dict[str, Any], allow_scan: bool = True) -> Tuple[bool, str]:
        """Cihazın çevrimiçi (online) durumunu, MAC ve güncel IP adresini doğrular."""
        dev_id = str(device.get("id", "")).strip()
        ip = str(device.get("ip", "")).strip()
        saved_mac = self._normalize_mac(device.get("mac"))

        if self._tcp_ping(ip):
            self._update_device_network_info(device, ip)
            return True, ip

        if allow_scan:
            try:
                scanned = tinytuya.deviceScan(False, 2)
                for sc_ip, sc_info in scanned.items():
                    sc_mac = self._normalize_mac(sc_info.get("mac"))
                    if (
                        sc_info.get("id") == dev_id
                        or sc_info.get("gwId") == dev_id
                        or (saved_mac and sc_mac and sc_mac == saved_mac)
                    ):
                        if self._tcp_ping(sc_ip):
                            self._update_device_network_info(device, sc_ip, sc_mac)
                            return True, sc_ip
            except Exception:
                pass

            if saved_mac:
                arp_ip = self._find_ip_by_mac_via_arp(saved_mac)
                if arp_ip and self._tcp_ping(arp_ip):
                    self._update_device_network_info(device, arp_ip, saved_mac)
                    return True, arp_ip

        return False, ip

    def get_devices_with_status(self) -> List[Dict[str, Any]]:
        """Tüm cihazları çevrimiçi/çevrimdışı (online) durum bilgisiyle getirir."""
        devices = self.get_devices()
        if not devices:
            return []

        results = [dict(d) for d in devices]
        with ThreadPoolExecutor(max_workers=min(len(results), 8)) as pool:
            tcp_states = list(pool.map(lambda d: self._tcp_ping(str(d.get("ip", "")).strip()), results))

        offline_indices = [i for i, ok in enumerate(tcp_states) if not ok]
        scanned = {}
        if offline_indices:
            try:
                scanned = tinytuya.deviceScan(False, 2)
            except Exception:
                scanned = {}

        for i, dev in enumerate(results):
            dev_id = str(dev.get("id", "")).strip()
            saved_mac = self._normalize_mac(dev.get("mac"))
            if tcp_states[i]:
                dev["online"] = True
                orig = self.get_device(dev_id)
                if orig:
                    self._update_device_network_info(orig, str(dev.get("ip", "")).strip())
                    if orig.get("mac"):
                        dev["mac"] = orig["mac"]
                continue

            found_online = False
            for sc_ip, sc_info in scanned.items():
                sc_mac = self._normalize_mac(sc_info.get("mac"))
                if (
                    sc_info.get("id") == dev_id
                    or sc_info.get("gwId") == dev_id
                    or (saved_mac and sc_mac and sc_mac == saved_mac)
                ):
                    if self._tcp_ping(sc_ip):
                        dev["ip"] = sc_ip
                        orig = self.get_device(dev_id)
                        if orig:
                            self._update_device_network_info(orig, sc_ip, sc_mac)
                            if orig.get("mac"):
                                dev["mac"] = orig["mac"]
                        found_online = True
                        break

            if not found_online and saved_mac:
                arp_ip = self._find_ip_by_mac_via_arp(saved_mac)
                if arp_ip and self._tcp_ping(arp_ip):
                    dev["ip"] = arp_ip
                    orig = self.get_device(dev_id)
                    if orig:
                        self._update_device_network_info(orig, arp_ip, saved_mac)
                        dev["mac"] = saved_mac
                    found_online = True

            dev["online"] = found_online

        return results

    def scan_and_update_ips(self) -> Dict[str, Any]:
        """
        Yerel ağda kapsamlı Tuya UDP (4s) + TCP 6668 + ARP MAC taraması yaparak
        IP'si değişen cihazları otomatik eşleştirir ve devices.json'ı günceller.
        """
        devices = self.get_devices()
        if not devices:
            return {"updated_count": 0, "online_count": 0, "devices": [], "open_ips": []}

        # 1. 4 saniyelik UDP broadcast taraması
        scanned: Dict[str, Any] = {}
        try:
            scanned = tinytuya.deviceScan(False, 4)
        except Exception:
            scanned = {}

        # 2. Yerel /24 alt ağında 6668 portu taraması (ARP tablosunu da tazeler)
        prefixes = self._get_local_subnets([d.get("ip", "") for d in devices])
        open_ips = self._probe_subnet_6668(prefixes, timeout=0.35)
        arp_map = self._read_arp_table()

        updated_count = 0
        online_count = 0
        updated_names: List[str] = []

        for dev in devices:
            dev_id = str(dev.get("id", "")).strip()
            dev_name = dev.get("name", dev_id)
            old_ip = str(dev.get("ip", "")).strip()
            saved_mac = self._normalize_mac(dev.get("mac"))
            matched_ip = None
            matched_mac = saved_mac

            # A) UDP taramasında Device ID veya MAC ile eşleştir
            for sc_ip, sc_info in scanned.items():
                sc_mac = self._normalize_mac(sc_info.get("mac"))
                if (
                    sc_info.get("id") == dev_id
                    or sc_info.get("gwId") == dev_id
                    or (saved_mac and sc_mac and sc_mac == saved_mac)
                ):
                    if sc_ip in open_ips or self._tcp_ping(sc_ip):
                        matched_ip = sc_ip
                        matched_mac = sc_mac or arp_map.get(sc_ip, "") or saved_mac
                        break

            # B) UDP kaçırdıysa ARP tablosundaki MAC adresiyle eşleştir
            if not matched_ip and saved_mac:
                for arp_ip, arp_mac in arp_map.items():
                    if arp_mac == saved_mac and (arp_ip in open_ips or self._tcp_ping(arp_ip)):
                        matched_ip = arp_ip
                        matched_mac = arp_mac
                        break

            # C) Mevcut kayıtlı IP 6668'e yanıt veriyorsa MAC bilgisini öğren
            if not matched_ip and (old_ip in open_ips or self._tcp_ping(old_ip)):
                matched_ip = old_ip
                matched_mac = arp_map.get(old_ip, "") or saved_mac

            if matched_ip:
                online_count += 1
                if matched_ip != old_ip:
                    updated_count += 1
                    updated_names.append(f"{dev_name}: {old_ip} -> {matched_ip}")
                self._update_device_network_info(dev, matched_ip, matched_mac)

        if updated_names:
            self.logger.add_log(
                status="INFO",
                message=f"Ağ taramasında {updated_count} cihazın IP adresi güncellendi: {', '.join(updated_names)}",
                details={"updated": updated_names, "open_ips": open_ips}
            )

        return {
            "updated_count": updated_count,
            "online_count": online_count,
            "open_ips": open_ips,
            "devices": self.get_devices_with_status()
        }

    def save_device(self, device_data: Dict[str, Any]) -> Dict[str, Any]:
        """Cihazı ekler veya günceller."""
        devices = self.get_devices()
        dev_id = device_data.get("id")
        
        # Varsayılan değerler
        if "version" not in device_data:
            device_data["version"] = 3.5
        if "control_type" not in device_data:
            device_data["control_type"] = 1
        if "commands" not in device_data:
            device_data["commands"] = {}

        updated = False
        for i, dev in enumerate(devices):
            if dev.get("id") == dev_id:
                devices[i] = device_data
                updated = True
                break
        if not updated:
            devices.append(device_data)

        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(devices, f, ensure_ascii=False, indent=2)

        return device_data

    def delete_device(self, device_id: str) -> bool:
        """Cihazı siler."""
        devices = self.get_devices()
        new_devices = [d for d in devices if d.get("id") != device_id]
        if len(new_devices) < len(devices):
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(new_devices, f, ensure_ascii=False, indent=2)
            return True
        return False

    def save_command(self, device_id: str, command_key: str, label: str, code: str) -> bool:
        """Cihaza yeni bir IR komutu ekler veya günceller."""
        devices = self.get_devices()
        for dev in devices:
            if dev.get("id") == device_id:
                if "commands" not in dev:
                    dev["commands"] = {}
                dev["commands"][command_key] = {
                    "label": label.strip() if label else command_key,
                    "code": code.strip(),
                    "updated_at": datetime.now().isoformat()
                }
                with open(self.data_file, "w", encoding="utf-8") as f:
                    json.dump(devices, f, ensure_ascii=False, indent=2)
                return True
        return False

    def delete_command(self, device_id: str, command_key: str) -> bool:
        """Cihazdan belirtilen komutu siler."""
        devices = self.get_devices()
        for dev in devices:
            if dev.get("id") == device_id:
                if "commands" in dev and command_key in dev["commands"]:
                    del dev["commands"][command_key]
                    with open(self.data_file, "w", encoding="utf-8") as f:
                        json.dump(devices, f, ensure_ascii=False, indent=2)
                    return True
        return False

    def _validate_device_keys(self, device_info: Dict[str, Any]) -> None:
        """Tuya Local Key, Device ID ve IP alanlarının ASCII/latin-1 uyumluluğunu doğrular."""
        dev_name = device_info.get("name", "Cihaz")
        local_key = str(device_info.get("local_key", "")).strip()
        dev_id = str(device_info.get("id", "")).strip()
        ip = str(device_info.get("ip", "")).strip()

        if not local_key:
            raise ValueError(f"'{dev_name}' cihazının Local Key değeri tanımlanmamış.")

        try:
            local_key.encode("latin1")
        except UnicodeEncodeError:
            raise ValueError(
                f"'{dev_name}' cihazının Local Key değerinde geçersiz veya Türkçe karakter var ('{local_key}'). "
                f"Tuya Local Key yalnızca 16 haneli standart ASCII karakterlerden oluşmalıdır."
            )

        try:
            dev_id.encode("latin1")
        except UnicodeEncodeError:
            raise ValueError(f"'{dev_name}' cihazının Device ID değerinde Türkçe karakter bulunamaz.")

        try:
            ip.encode("latin1")
        except UnicodeEncodeError:
            raise ValueError(f"'{dev_name}' cihazının IP adresinde geçersiz karakter bulundu.")

    def _create_tuya_device(self, device_info: Dict[str, Any]) -> tinytuya.Contrib.IRRemoteControlDevice:
        """
        Tuya S16 v3.5 donanımı için IRRemoteControlDevice nesnesi oluşturur.
        Genel status() çağrısı Err 900 döneceğinden status sorgusu atlanır.
        """
        self._validate_device_keys(device_info)

        dev_id = str(device_info.get("id", "")).strip()
        ip = str(device_info.get("ip", "")).strip()
        local_key = str(device_info.get("local_key", "")).strip()
        version = float(device_info.get("version", 3.5))
        control_type = int(device_info.get("control_type", 1))

        ir_dev = tinytuya.Contrib.IRRemoteControlDevice(
            dev_id=dev_id,
            address=ip,
            local_key=local_key,
            version=version,
            control_type=control_type
        )
        ir_dev.set_socketTimeout(5)
        return ir_dev

    def send_command(
        self,
        device_id: str,
        command_key: Optional[str] = None,
        raw_code: Optional[str] = None,
        source: str = "manual"
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Belirtilen cihaza Base64 IR kodunu gönderir.
        
        Args:
            device_id: Cihaz kimliği
            command_key: Kayıtlı komut anahtarı (örn: 'power_on')
            raw_code: Doğrudan gönderilmek istenen Base64 IR kodu (opsiyonel)
            source: Tetikleme kaynağı ('manual' veya 'scheduler')
            
        Returns:
            (success: bool, message: str, payload_details: dict)
        """
        device = self.get_device(device_id)
        if not device:
            msg = f"Cihaz bulunamadı: {device_id}"
            self.logger.add_log(
                status="ERROR",
                message=msg,
                device_id=device_id,
                command_key=command_key
            )
            return False, msg, {}

        dev_name = device.get("name", device_id)
        code_to_send = raw_code
        cmd_label = command_key

        if not code_to_send and command_key:
            cmd_data = device.get("commands", {}).get(command_key)
            if not cmd_data:
                msg = f"'{dev_name}' cihazında '{command_key}' komutu bulunamadı."
                self.logger.add_log(
                    status="ERROR",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    command_key=command_key
                )
                return False, msg, {}
            code_to_send = cmd_data.get("code")
            cmd_label = cmd_data.get("label", command_key)

        if not code_to_send:
            msg = "Gönderilecek geçerli bir Base64 IR kodu bulunamadı."
            self.logger.add_log(
                status="ERROR",
                message=msg,
                device_id=device_id,
                device_name=dev_name,
                command_key=command_key
            )
            return False, msg, {}

        try:
            self._validate_device_keys(device)
            is_online, resolved_ip = self.check_device_online(device, allow_scan=True)
            if not is_online:
                msg = f"'{dev_name}' ({resolved_ip}) cihazı çevrimdışı (offline) olduğu için '{cmd_label}' komutu gönderilemedi."
                self.logger.add_log(
                    status="ERROR",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    command_key=command_key,
                    command_label=cmd_label,
                    details={"online": False, "ip": resolved_ip, "source": source}
                )
                return False, msg, {"online": False, "ip": resolved_ip}

            # Kullanıcının çalışan referans betiğindeki gibi IRRemoteControlDevice.send_button()
            # kullanılır (control_type=1 için DPS 201 key1 önüne '1' ekleyerek ham Base64 formatını bildirir).
            ir_device = self._create_tuya_device(device)
            response = ir_device.send_button(code_to_send.strip())
            
            # Tinytuya yanıtını değerlendir
            is_err = False
            err_msg = ""
            if isinstance(response, dict) and "Error" in response:
                is_err = True
                err_msg = response["Error"]

            if is_err:
                msg = f"IR komutu gönderilirken Tuya hatası oluştu: {err_msg}"
                self.logger.add_log(
                    status="ERROR",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    command_key=command_key,
                    command_label=cmd_label,
                    details={"response": response, "source": source}
                )
                return False, msg, {"response": response}

            msg = f"'{dev_name}' cihazına '{cmd_label}' komutu başarıyla iletildi."
            self.logger.add_log(
                status="SUCCESS",
                message=msg,
                device_id=device_id,
                device_name=dev_name,
                command_key=command_key,
                command_label=cmd_label,
                details={"source": source, "response": response}
            )
            return True, msg, {"response": response}

        except Exception as e:
            msg = f"IR gönderim hatası ({dev_name}): {str(e)}"
            self.logger.add_log(
                status="ERROR",
                message=msg,
                device_id=device_id,
                device_name=dev_name,
                command_key=command_key,
                command_label=cmd_label,
                details={"error": str(e), "source": source}
            )
            return False, msg, {"error": str(e)}

    def _learn_s16_direct(self, device_info: Dict[str, Any], timeout: int = 15) -> Tuple[bool, str, Optional[str]]:
        """
        Tuya S16 v3.5 donanımı için doğrudan, kesintisiz kalıcı soket (persistent socket)
        üzerinden çalışan güvenilir IR öğrenme motoru.
        
        tinytuya.Contrib.IRRemoteControlDevice içindeki soket kapanma ve zaman aşımı
        hatalarını bertaraf eder; S16'nın çalışma modu boyunca açık kalan tek bir
        TCP oturumu üzerinden DPS 201/202 paketlerini dinler.
        """
        dev_name = device_info.get("name", "Cihaz")
        dev_id = str(device_info.get("id", "")).strip()
        ip = str(device_info.get("ip", "")).strip()
        local_key = str(device_info.get("local_key", "")).strip()
        version = float(device_info.get("version", 3.5))

        is_online, ip = self.check_device_online(device_info, allow_scan=True)
        if not is_online:
            msg = f"'{dev_name}' ({ip}) cihazı çevrimdışı (offline) olduğu için öğrenme modu başlatılamadı."
            self.logger.add_log(
                status="ERROR",
                message=msg,
                device_id=dev_id,
                device_name=dev_name,
                details={"online": False, "ip": ip}
            )
            return False, msg, None

        d = tinytuya.Device(
            dev_id=dev_id,
            address=ip,
            local_key=local_key,
            version=version
        )
        # 1. Soket kesinlikle açık tutulmalıdır (S16 soket kopunca study modundan çıkar!)
        d.set_socketPersistent(True)
        d.set_socketTimeout(5.0)

        # 2. Önce takılı kalmış study modunu temizle, sonra Öğrenme Moduna Al (nowait=True)
        try:
            d.set_value("201", json.dumps({"control": "study_exit"}), nowait=True)
            time.sleep(0.2)
            d.set_value("201", json.dumps({"control": "study"}), nowait=True)
        except Exception as e:
            try:
                d.close()
            except Exception:
                pass
            return False, f"'{dev_name}' öğrenme moduna geçirilemedi: {str(e)}", None

        # 3. Kumanda sinyalini aktif açık soket üzerinden dinle
        end_time = time.time() + timeout
        learned_code = None

        try:
            while time.time() < end_time:
                remaining = end_time - time.time()
                if remaining <= 0:
                    break

                # Sokette paket hazır olana kadar bekle; böylece socket.recv timeout alıp bağlantıyı kapatmaz!
                sock = getattr(d, "socket", None)
                if not sock or not hasattr(sock, "fileno") or sock.fileno() == -1:
                    d._get_socket(False)
                    sock = getattr(d, "socket", None)
                    if not sock:
                        time.sleep(0.3)
                        continue

                readable, _, _ = select.select([sock], [], [], min(remaining, 0.5))
                if readable:
                    try:
                        raw_msg = d._receive()
                        if raw_msg and raw_msg.payload:
                            decoded = d._decode_payload(raw_msg.payload)
                            if isinstance(decoded, dict):
                                dps = decoded.get("dps", {})
                                if not dps and "data" in decoded and isinstance(decoded["data"], dict):
                                    dps = decoded["data"].get("dps", {})

                                # Tüm olası IR öğrenme kanallarını tara (202, 2, 7, 201)
                                for dp_key in ("202", "2", "7", "201"):
                                    val = dps.get(dp_key)
                                    if not val:
                                        continue
                                    val_str = str(val).strip()
                                    if val_str.startswith("{"):
                                        try:
                                            p = json.loads(val_str)
                                            if isinstance(p, dict):
                                                for k in ("key1", "study_code", "base64_code", "code"):
                                                    if k in p and len(str(p[k]).strip()) > 6:
                                                        learned_code = str(p[k]).strip()
                                                        break
                                        except Exception:
                                            pass
                                    elif len(val_str) > 6 and val_str.lower() not in ("study", "study_exit"):
                                        learned_code = val_str

                                    if learned_code:
                                        break
                                if learned_code:
                                    break
                    except Exception as e:
                        logger.warning(f"S16 veri ayrıştırma uyarısı: {e}")

        finally:
            # 4. Öğrenme modundan temiz çıkış yap ve soketi kapat
            try:
                d.set_value("201", json.dumps({"control": "study_exit"}), nowait=True)
            except Exception:
                pass
            try:
                d.close()
            except Exception:
                pass

        if learned_code:
            # Başta veya sonda olabilecek tırnak/boşlukları temizle
            cleaned_code = learned_code.strip().strip('"').strip("'")
            msg = f"'{dev_name}' kumanda sinyalini başarıyla öğrendi."
            self.logger.add_log(
                status="SUCCESS",
                message=msg,
                device_id=dev_id,
                device_name=dev_name,
                details={"learned_code_len": len(cleaned_code)}
            )
            return True, msg, cleaned_code
        else:
            msg = f"'{dev_name}' ({ip}) zaman aşımı süresince ({timeout}s) kumanda sinyali algılayamadı."
            self.logger.add_log(
                status="WARNING",
                message=msg,
                device_id=dev_id,
                device_name=dev_name,
                details={"timeout": timeout, "ip": ip}
            )
            return False, msg, None

    def learn_command(self, device_id: str, timeout: int = 25) -> Tuple[bool, str, Optional[str]]:
        """
        Cihazı öğrenme moduna alarak bir kumanda sinyalini dinler.
        
        Args:
            device_id: Cihaz kimliği
            timeout: Bekleme süresi (saniye)
            
        Returns:
            (success: bool, message: str, base64_code: Optional[str])
        """
        device = self.get_device(device_id)
        if not device:
            return False, f"Cihaz bulunamadı: {device_id}", None

        dev_name = device.get("name", device_id)
        control_type = int(device.get("control_type", 1))

        try:
            self._validate_device_keys(device)

            if control_type == 1:
                return self._learn_s16_direct(device, timeout=timeout)

            # control_type != 1 için standart tinytuya fallback
            ir_device = self._create_tuya_device(device)
            ir_device.set_socketPersistent(True)
            code = ir_device.receive_button(timeout=timeout)
            
            if code and isinstance(code, str) and len(code) > 10:
                msg = f"'{dev_name}' kumanda sinyalini başarıyla öğrendi."
                self.logger.add_log(
                    status="SUCCESS",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    details={"learned_code_len": len(code)}
                )
                return True, msg, code
            elif isinstance(code, dict) and "Error" in code:
                err_msg = code.get("Error", "Bağlantı hatası")
                err_num = code.get("Err", "")
                msg = (
                    f"'{dev_name}' cihazına bağlanılamadı: {err_msg} (Hata Kodu: {err_num}). "
                    f"Lütfen cihazın açık olduğundan, yerel IP ({device.get('ip')}), Device ID ve Local Key bilgilerinin doğruluğundan emin olun."
                )
                self.logger.add_log(
                    status="ERROR",
                    message=msg,
                    device_id=device_id,
                    device_name=dev_name,
                    details={"tuya_response": code}
                )
                return False, msg, None
            else:
                msg = f"'{dev_name}' zaman aşımı süresince ({timeout}s) kumanda sinyali algılayamadı."
                return False, msg, None

        except Exception as e:
            msg = f"Öğrenme modu hatası ({dev_name}): {str(e)}"
            self.logger.add_log(
                status="ERROR",
                message=msg,
                device_id=device_id,
                device_name=dev_name,
                details={"error": str(e)}
            )
            return False, msg, None
