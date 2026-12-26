# Tuya Local IR - Lubuntu Sunucu Taşıma ve Kurulum Kılavuzu

Bu paket, `Tuya Local IR Otomasyon ve Zamanlama Merkezi`ni yeni kurulmuş bir **Lubuntu** sistemine sıfırdan taşımak, çevrimdışı (internetsiz) veya çevrimiçi olarak tek komutla kurmak için hazırlanmıştır.

---

## 1. Projeyi Yeni Lubuntu Makinesine Taşıma Seçenekleri

### Yöntem A: USB Bellek ile Taşıma (En Basit)
1. `/home/nahita/tuya-local-gui.tar.gz` (veya `tuya-local-gui.zip`) dosyasını bir USB belleğe kopyalayın.
2. USB belleği Lubuntu makinesine takın ve arşivi kullanıcının ev dizinine (`/home/<kullanici>/`) kopyalayın.
3. Arşivi çıkartın:
   ```bash
   tar -xzvf tuya-local-gui.tar.gz
   cd tuya-local-gui
   ```

### Yöntem B: Ağ Üzerinden (SCP / SSH) ile Taşıma
Mevcut makineden Lubuntu makinesine doğrudan göndermek için terminalde çalıştırın:
```bash
# Örnek: scp /home/nahita/tuya-local-gui.tar.gz <kullanici>@<lubuntu-ip>:~/
scp /home/nahita/tuya-local-gui.tar.gz lubuntu-user@192.168.1.X:~/
```
Lubuntu makinesinde arşivi açın:
```bash
tar -xzvf tuya-local-gui.tar.gz
cd tuya-local-gui
```

---

## 2. Tek Komutla Otomatik Kurulum

Lubuntu makinesinde proje dizinine girdikten sonra kurulum betiğini çalıştırın:
```bash
chmod +x install.sh start.sh
./install.sh
```

### `install.sh` Neler Yapar?
1. **Python3 ve venv:** Sistemde `python3` ve `python3-venv` paketlerini kontrol eder, eksikse tamamlar.
2. **Offline-First Kurulum:** Paket içerisindeki `wheels/` klasörünü kullanarak **hiç internete bağlanmadan** Flask, TinyTuya, APScheduler ve tüm bağımlılıkları sanal ortama (`venv/`) kurar.
3. **Güç Yönetimi İzni:** Web arayüzündeki "Sunucuyu Kapat" ve "Yeniden Başlat" butonlarının şifresiz çalışabilmesi için `/etc/sudoers.d/tuya-power` yapılandırmasını ekler.
4. **Systemd Servisi:** `tuya-local-gui.service` servisini kurar ve etkinleştirir. Böylece Lubuntu sunucusu her açıldığında kullanıcı oturumu açılmasa dahi Tuya merkezi **arka planda otomatik başlar**.

---

## 3. Web Arayüzüne Erişim

Kurulum bittiğinde ekranda yerel IP adresi yazacaktır. Aynı yerel Wi-Fi veya Ethernet ağına bağlı herhangi bir telefondan, tabletten veya bilgisayardan tarayıcıyı açıp girin:

```text
http://<lubuntu-ip>:5000
```
*(Örnek: `http://192.168.1.150:5000`)*

---

## 4. Yönetim Komutları

* **Servis Durumunu Kontrol Etme:**
  ```bash
  sudo systemctl status tuya-local-gui
  ```
* **Servisi Yeniden Başlatma:**
  ```bash
  sudo systemctl restart tuya-local-gui
  ```
* **Servisi Durdurma:**
  ```bash
  sudo systemctl stop tuya-local-gui
  ```
* **Canlı Logları / Hataları İzleme:**
  ```bash
  journalctl -u tuya-local-gui -f
  ```
* **Servisi Kullanmadan Manuel Başlatma:**
  ```bash
  ./start.sh
  ```
