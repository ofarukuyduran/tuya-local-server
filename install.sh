#!/usr/bin/env bash
# ==============================================================================
# Tuya Local IR Otomasyon Merkezi - Lubuntu Kurulum & Servis Kurucu Betiği
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CURRENT_USER="$(whoami)"
cd "$SCRIPT_DIR"

echo "==========================================================="
echo "   Tuya Local IR - Lubuntu Otomatik Kurulum ve Yapılandırma"
echo "==========================================================="
echo " Hedef Dizin: $SCRIPT_DIR"
echo " Kullanıcı   : $CURRENT_USER"
echo "-----------------------------------------------------------"

# 1. Python3 ve Venv Kontrolü
if ! command -v python3 >/dev/null 2>&1; then
    echo "[!] python3 bulunamadı. Kuruluyor..."
    sudo apt update && sudo apt install -y python3 python3-venv python3-pip
fi

# python3-venv paketinin kurulu olup olmadığını kontrol et
if ! python3 -m venv --help >/dev/null 2>&1; then
    echo "[!] python3-venv paketi eksik. Kuruluyor..."
    sudo apt update && sudo apt install -y python3-venv python3-pip
fi

# 2. Sanal Ortam (venv) Oluşturma
echo "[1/4] Python sanal ortamı (venv) hazırlanıyor..."
if [ ! -d "$SCRIPT_DIR/venv" ]; then
    python3 -m venv "$SCRIPT_DIR/venv"
fi

# 3. Bağımlılıkların Yüklenmesi (Çevrimdışı Wheels Öncelikli)
echo "[2/4] Python paketleri kuruluyor (Offline-First)..."
if [ -d "$SCRIPT_DIR/wheels" ] && [ "$(ls -A "$SCRIPT_DIR/wheels" 2>/dev/null)" ]; then
    echo "  -> 'wheels/' klasöründeki çevrimdışı paketler yükleniyor..."
    "$SCRIPT_DIR/venv/bin/pip" install --no-index --find-links="$SCRIPT_DIR/wheels" -r requirements.txt || {
        echo "  [!] Çevrimdışı yükleme başarısız oldu, internet üzerinden deneniyor..."
        "$SCRIPT_DIR/venv/bin/pip" install -r requirements.txt
    }
else
    echo "  -> İnternet üzerinden pip ile yükleniyor..."
    "$SCRIPT_DIR/venv/bin/pip" install -r requirements.txt
fi

# 4. Sunucu Güç Yetkilendirmesi (Web Arayüzünden Kapatma / Yeniden Başlatma İçin)
echo "[3/4] Web arayüzü güç kontrolleri için sudo yetkisi ayarlanıyor..."
if command -v sudo >/dev/null 2>&1; then
    SUDOERS_FILE="/etc/sudoers.d/tuya-power"
    echo "$CURRENT_USER ALL=(ALL) NOPASSWD: /sbin/reboot, /sbin/poweroff, /bin/systemctl" | sudo tee "$SUDOERS_FILE" >/dev/null
    sudo chmod 0440 "$SUDOERS_FILE"
    echo "  -> $SUDOERS_FILE başarıyla oluşturuldu."
fi

# 5. Otomatik Başlatma Servisi (Systemd)
echo "[4/4] Sistem açılışında otomatik çalışma servisi (systemd) kuruluyor..."
SERVICE_FILE="/etc/systemd/system/tuya-local-gui.service"

sed -e "s|CURRENT_USER|$CURRENT_USER|g" \
    -e "s|CURRENT_DIR|$SCRIPT_DIR|g" \
    "$SCRIPT_DIR/tuya-local-gui.service" | sudo tee "$SERVICE_FILE" >/dev/null

sudo chmod 644 "$SERVICE_FILE"
sudo systemctl daemon-reload
sudo systemctl enable tuya-local-gui.service
sudo systemctl restart tuya-local-gui.service

echo ""
echo "==========================================================="
echo "   KURULUM BAŞARIYLA TAMAMLANDI! 🎉"
echo "==========================================================="
IP_ADDR=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "127.0.0.1")
echo " Servis Durumu       : Aktif (systemd ile açılışta otomatik çalışır)"
echo " Web Arayüzü (Yerel) : http://${IP_ADDR}:5000"
echo " Yerel Makine        : http://127.0.0.1:5000"
echo "-----------------------------------------------------------"
echo " Yararlı Komutlar:"
echo "   Servis Durumu     : sudo systemctl status tuya-local-gui"
echo "   Servisi Yeniden Başlat : sudo systemctl restart tuya-local-gui"
echo "   Canlı Logları İzle: journalctl -u tuya-local-gui -f"
echo "   Manuel Çalıştırma : ./start.sh"
echo "==========================================================="
