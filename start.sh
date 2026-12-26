#!/usr/bin/env bash
# ==============================================================================
# Tuya Local IR Otomasyon ve Zamanlama Merkezi - Başlatma Betiği
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Sanal ortam kontrolü
if [ -f "$SCRIPT_DIR/venv/bin/python3" ]; then
    PYTHON_BIN="$SCRIPT_DIR/venv/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
else
    echo "HATA: python3 bulunamadı! Lütfen önce './install.sh' betiğini çalıştırın."
    exit 1
fi

IP_ADDR=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "127.0.0.1")

echo "==========================================================="
echo "   Tuya Local IR Otomasyon Merkezi Başlatılıyor...        "
echo "==========================================================="
echo " Yerel Ağ Arayüz Adresi : http://${IP_ADDR}:5000"
echo " Yerel Makine Adresi    : http://127.0.0.1:5000"
echo "-----------------------------------------------------------"
echo " Sunucuyu durdurmak için : CTRL + C"
echo "==========================================================="

exec "$PYTHON_BIN" app.py
