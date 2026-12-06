#!/data/data/com.termux/files/usr/bin/bash
# One-time setup on the Android tablet, inside Termux.
# Run from the repo folder:  bash scripts/termux-setup.sh
set -e

echo "Installing Python and build tools (this can take 10-20 minutes the first time)..."
pkg update -y
pkg install -y python git clang rust binutils python-cryptography

# Build the pure-Python versions of these libraries: faster and fewer surprises.
export AIOHTTP_NO_EXTENSIONS=1 MULTIDICT_NO_EXTENSIONS=1 YARL_NO_EXTENSIONS=1 \
       FROZENLIST_NO_EXTENSIONS=1 PROPCACHE_NO_EXTENSIONS=1
pip install -r requirements.txt

# Start the remote automatically when the tablet boots (needs the Termux:Boot app).
mkdir -p ~/.termux/boot
cat > ~/.termux/boot/start-remote.sh <<BOOT
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
cd "$PWD"
python -m remote >> ~/remote.log 2>&1
BOOT
chmod +x ~/.termux/boot/start-remote.sh

echo
echo "Done. Start the remote with:  bash scripts/start.sh"
echo "Then open http://localhost:8080 in Chrome."
