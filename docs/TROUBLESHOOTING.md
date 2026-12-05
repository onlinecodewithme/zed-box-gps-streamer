# Troubleshooting

## Common Issues

### No GPS Fix (mode: 1)

**Symptoms:** Position shows `0.0, 0.0`, mode is 1, no satellites used.

**Solutions:**
1. **Antenna visibility**: The GNSS antenna must have clear sky visibility. It will not work indoors or near buildings.
2. **Cold start**: First fix after power-on can take 30-60 seconds. RTK-capable receivers (ZED-F9P) may take longer.
3. **Check antenna connection**: Ensure the active antenna is properly connected to the ZED-F9P.
4. **Verify with gpsd directly**:
   ```bash
   gpspipe -w -n 20 | grep TPV
   ```

### Permission Denied on /dev/ttyACM0

**Error:** `Permission denied: '/dev/ttyACM0'`

**Solution:**
```bash
sudo usermod -aG dialout $USER
# Log out and back in for group change to take effect
```

### gpsd Not Running

**Error:** `Connection refused` to port 2947

**Solution:**
```bash
# Check status
sudo systemctl status gpsd

# Start and enable
sudo systemctl start gpsd
sudo systemctl enable gpsd

# Verify device is detected
ls -la /dev/ttyACM0
ls -la /dev/serial/by-id/
```

### GPS Streamer Service Fails to Start

**Steps:**
```bash
# Check service logs
journalctl -u gps-streamer -n 50 --no-pager

# Check if ports are in use
ss -tlnp | grep -E '5555|8080'

# Try running manually
cd ~/xavier_gps_streamer   # or wherever the project is deployed
python -m gps_streamer
```

### ZMQ Subscriber Not Receiving Data

**Possible causes:**
1. **Firewall**: Port 5555 may be blocked
   ```bash
   sudo ufw allow 5555/tcp
   ```
2. **Wrong host**: Ensure you're connecting to the correct IP
   ```bash
   hostname -I
   ```
3. **Topic mismatch**: Subscriber must subscribe to `gps.position` (or empty string for all)
4. **Slow joiner syndrome**: ZMQ PUB drops messages sent before any subscriber connects. This is normal — subscribers will start receiving after they connect.

### WebSocket Disconnects Frequently

**Possible causes:**
1. **Network instability**: Check WiFi signal or cable connection
2. **Firewall/proxy**: Some corporate networks block WebSocket upgrades
3. **Client-side**: Ensure the client handles reconnection (the dashboard does this automatically)

### High Latency

**Diagnosis:**
```bash
# Check system load
htop

# Check gpsd latency
gpspipe -w | python3 -c "
import sys, json, time
for line in sys.stdin:
    data = json.loads(line)
    if data.get('class') == 'TPV':
        gps_time = data.get('time', '')
        print(f'GPS time: {gps_time}, system time: {time.time():.3f}')
"
```

**Solutions:**
1. Reduce `zmq.hwm` to drop stale messages faster
2. Ensure no other processes are hogging the CPU
3. Check if `gpsd` is introducing latency with: `systemctl status gpsd`

## Service Management

```bash
# Start / stop / restart
sudo systemctl start   gps-streamer
sudo systemctl stop    gps-streamer
sudo systemctl restart gps-streamer

# View live logs
journalctl -u gps-streamer -f

# View recent errors
journalctl -u gps-streamer -p err -n 20

# Check boot-time startup order
systemd-analyze plot > /tmp/boot.svg

# Disable auto-start
sudo systemctl disable gps-streamer
```

## Diagnostic Commands

```bash
# GPS device info
udevadm info --query=all --name=/dev/ttyACM0

# gpsd raw data
gpspipe -r -n 10    # Raw NMEA sentences
gpspipe -w -n 10    # JSON format

# Network ports
ss -tlnp | grep -E '2947|5555|8080'

# System resources
free -h
df -h
uptime

# Python environment
python3 -m gps_streamer --version
pip3 list | grep -E 'zmq|msgpack|fastapi|uvicorn|gpsd'
```
