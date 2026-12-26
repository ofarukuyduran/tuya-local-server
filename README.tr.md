<p align="center">
  <a href="README.md">🇬🇧 English</a> | <b>🇹🇷 Türkçe</b>
</p>

# Tuya Local Server

Tuya Smart IR (S16 v3.5, `control_type=1` ve benzeri) cihazlarını **bulut ve internet bağlantısı olmadan** yalnızca yerel ağ üzerinden yönetmek, IR sinyali öğrenmek, zamanlamak ve izlemek için geliştirilmiş Flask tabanlı yerel otomasyon sunucusu.

---

## Öne Çıkan Özellikler

- **Tamamen Yerel Kontrol (Offline-First):** Harici CDN veya Tuya Cloud bağımlılığı olmadan yerel ağda çalışır.
- **Evrensel IR Öğrenme ve Gönderme:** Klima, TV vb. kumandaların Base64 IR kodlarını kalıcı soket (`select.select`) üzerinden öğrenir ve gönderir.
- **Canlı Çevrimiçi/Çevrimdışı Denetimi:** Cihazların `6668` portu üzerinden erişilebilirliğini kontrol eder; çevrimdışı cihazlarda komut butonlarını devre dışı bırakır ve hata logu yazar.
- **Otomatik IP & MAC Eşleştirme:** Yerel ağda UDP taraması, `6668` port taraması ve ARP tablosu (`/proc/net/arp`) üzerinden IP'si değişen cihazları otomatik günceller.
- **Zamanlama ve Tatil/İstisna Takvimi:** Haftalık zamanlama kuralları ile resmi/özel tatil günlerinde tetiklemeyi atlama desteği.
- **Mobil Uyumlu Arayüz & Web Terminal:** Alt gezinme çubuğu ve sunucu yönetimi için dahili web terminali (`systemctl` güç kontrolleri dahil).

---

## Kurulum (Linux / Lubuntu)

### 1. Depoyu Klonlayın
```bash
git clone https://github.com/ofarukuyduran/tuya-local-server.git
cd tuya-local-server
```

### 2. Tek Komutla Otomatik Kurulum (`systemd` servisi ile)
```bash
chmod +x install.sh start.sh
./install.sh
```

`install.sh`:
1. `python3` ve `python3-venv` kurulumunu kontrol eder.
2. `venv/` sanal ortamını oluşturur ve `requirements.txt` bağımlılıklarını yükler (`wheels/` klasörü mevcutsa önce çevrimdışı kurar).
3. Web arayüzü güç butonları için `/etc/sudoers.d/tuya-power` yetkisini tanımlar.
4. `tuya-local-gui.service` servisini kurup başlatır.

### Manuel Başlatma (Servis Kurmadan)
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./start.sh
```

---

## Web Arayüzüne Erişim

Aynı yerel ağdaki herhangi bir cihazdan tarayıcıyla bağlanın:
```text
http://<sunucu-ip>:5000
```

İlk çalıştırmada `data/devices.json`, `data/schedules.json`, `data/holidays.json` ve `data/logs.json` dosyaları otomatik olarak oluşturulur. Örnek veri yapısı için `data/sample_template.json` dosyasına bakabilirsiniz.

---

## Yönetim Komutları

- **Servis Durumu:** `sudo systemctl status tuya-local-gui`
- **Yeniden Başlat:** `sudo systemctl restart tuya-local-gui`
- **Durdur:** `sudo systemctl stop tuya-local-gui`
- **Canlı Loglar:** `journalctl -u tuya-local-gui -f`
