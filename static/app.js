/**
 * GPS Streamer Dashboard — Client-side Application
 *
 * Handles WebSocket connection to the GPS streamer, updates the UI
 * in real-time, renders the satellite sky plot, and manages the
 * Leaflet position map.
 */

(function () {
    'use strict';

    // ─── Configuration ─────────────────────────────────────────

    const WS_RECONNECT_BASE_MS = 1000;
    const WS_RECONNECT_MAX_MS = 15000;
    const HEALTH_POLL_MS = 3000;
    const TRAIL_MAX_POINTS = 200;
    const MAP_DEFAULT_ZOOM = 17;

    // ─── State ─────────────────────────────────────────────────

    let ws = null;
    let wsReconnectDelay = WS_RECONNECT_BASE_MS;
    let wsReconnectTimer = null;
    let messageCount = 0;
    let rateCounter = 0;
    let rateWindowStart = performance.now();
    let currentRate = 0;
    let map = null;
    let positionMarker = null;
    let accuracyCircle = null;
    let trailPolyline = null;
    let trailPoints = [];
    let mapInitialized = false;
    let autoCenter = true;
    let satellites = [];
    let lastPosition = null;
    let startTime = Date.now();

    // ─── DOM References ────────────────────────────────────────

    const dom = {
        connectionStatus: document.getElementById('connection-status'),
        statusText: document.querySelector('#connection-status .status-text'),
        headerRate: document.getElementById('header-rate'),
        headerUptime: document.getElementById('header-uptime'),
        fixBanner: document.getElementById('fix-banner'),
        fixModeText: document.getElementById('fix-mode-text'),
        fixAccuracy: document.getElementById('fix-accuracy'),
        valLat: document.getElementById('val-lat'),
        valLon: document.getElementById('val-lon'),
        valAlt: document.getElementById('val-alt'),
        valSpeed: document.getElementById('val-speed'),
        valTrack: document.getElementById('val-track'),
        valSats: document.getElementById('val-sats'),
        statRate: document.getElementById('stat-rate'),
        statLatency: document.getElementById('stat-latency'),
        statTotal: document.getElementById('stat-total'),
        statClients: document.getElementById('stat-clients'),
        satSummary: document.getElementById('sat-summary'),
        skyPlot: document.getElementById('sky-plot'),
        btnCenterMap: document.getElementById('btn-center-map'),
        endpointZmq: document.getElementById('endpoint-zmq'),
        endpointWs: document.getElementById('endpoint-ws'),
        endpointRest: document.getElementById('endpoint-rest'),
    };

    // ─── Initialization ────────────────────────────────────────

    function init() {
        populateEndpoints();
        initMap();
        connectWebSocket();
        startHealthPolling();
        startRateCalculation();
        startUptimeCounter();

        dom.btnCenterMap.addEventListener('click', () => {
            autoCenter = true;
            if (lastPosition && lastPosition.lat !== 0) {
                map.setView([lastPosition.lat, lastPosition.lon], MAP_DEFAULT_ZOOM);
            }
        });

        // Disable auto-center when user drags the map
        if (map) {
            map.on('dragstart', () => { autoCenter = false; });
        }
    }

    // ─── Endpoint Display ──────────────────────────────────────

    function populateEndpoints() {
        const host = window.location.hostname;
        const port = window.location.port || '8080';
        dom.endpointZmq.textContent = `tcp://${host}:5555`;
        dom.endpointWs.textContent = `ws://${host}:${port}/ws/stream`;
        dom.endpointRest.textContent = `http://${host}:${port}/api/position`;
    }

    // ─── WebSocket ─────────────────────────────────────────────

    function connectWebSocket() {
        if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
            return;
        }

        setConnectionStatus('connecting');

        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const url = `${proto}//${window.location.host}/ws/stream`;

        ws = new WebSocket(url);

        ws.onopen = () => {
            wsReconnectDelay = WS_RECONNECT_BASE_MS;
            setConnectionStatus('connected');
            console.log('[GPS] WebSocket connected');
        };

        ws.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                if (data.type === 'heartbeat') return;
                handlePositionUpdate(data);
            } catch (e) {
                console.warn('[GPS] Parse error:', e);
            }
        };

        ws.onclose = (event) => {
            setConnectionStatus('disconnected');
            console.log('[GPS] WebSocket closed:', event.code, event.reason);
            scheduleReconnect();
        };

        ws.onerror = (error) => {
            console.error('[GPS] WebSocket error:', error);
        };
    }

    function scheduleReconnect() {
        if (wsReconnectTimer) clearTimeout(wsReconnectTimer);
        wsReconnectTimer = setTimeout(() => {
            console.log(`[GPS] Reconnecting (delay: ${wsReconnectDelay}ms)...`);
            connectWebSocket();
            wsReconnectDelay = Math.min(wsReconnectDelay * 1.5, WS_RECONNECT_MAX_MS);
        }, wsReconnectDelay);
    }

    function setConnectionStatus(status) {
        dom.connectionStatus.className = `status-indicator ${status}`;
        const labels = {
            connected: 'Connected',
            disconnected: 'Disconnected',
            connecting: 'Connecting...',
        };
        dom.statusText.textContent = labels[status] || status;
    }

    // ─── Position Update Handler ───────────────────────────────

    function handlePositionUpdate(pos) {
        lastPosition = pos;
        messageCount++;
        rateCounter++;

        // Fix banner
        updateFixBanner(pos);

        // Coordinate values
        if (pos.mode >= 2) {
            updateCoordValue('val-lat', formatCoord(pos.lat, 'lat'));
            updateCoordValue('val-lon', formatCoord(pos.lon, 'lon'));
            updateCoordValue('val-alt', pos.alt !== null ? pos.alt.toFixed(1) : '—');
            updateCoordValue('val-speed', pos.speed !== null ? pos.speed.toFixed(2) : '—');
            updateCoordValue('val-track', pos.track !== null ? pos.track.toFixed(1) : '—');
        } else {
            updateCoordValue('val-lat', '—');
            updateCoordValue('val-lon', '—');
            updateCoordValue('val-alt', '—');
            updateCoordValue('val-speed', '—');
            updateCoordValue('val-track', '—');
        }

        updateCoordValue('val-sats', `${pos.sats_used} / ${pos.sats_visible}`);

        // Latency
        if (pos.local_ts && pos.ts) {
            const latencyMs = ((pos.local_ts - pos.ts) * 1000).toFixed(0);
            dom.statLatency.textContent = latencyMs > 0 && latencyMs < 60000 ? latencyMs : '—';
        }

        // Total messages
        dom.statTotal.textContent = formatNumber(messageCount);

        // Update map
        if (pos.mode >= 2 && pos.lat !== 0 && pos.lon !== 0) {
            updateMap(pos);
        }
    }

    function updateCoordValue(id, value) {
        const el = document.getElementById(id);
        if (!el) return;
        const prev = el.textContent;
        el.textContent = value;
        if (prev !== value && value !== '—') {
            const card = el.closest('.coord-card');
            if (card) {
                card.classList.remove('updated');
                void card.offsetWidth; // Force reflow
                card.classList.add('updated');
            }
        }
    }

    function updateFixBanner(pos) {
        const banner = dom.fixBanner;
        const modeText = dom.fixModeText;
        const accuracy = dom.fixAccuracy;

        banner.className = 'fix-banner';

        if (pos.mode >= 3) {
            banner.classList.add('fix-3d');
            modeText.textContent = '3D Fix';
            const eph = pos.eph !== null ? `±${pos.eph.toFixed(1)}m H` : '';
            const epv = pos.epv !== null ? ` / ±${pos.epv.toFixed(1)}m V` : '';
            accuracy.textContent = eph + epv || 'Accuracy data pending';
        } else if (pos.mode === 2) {
            banner.classList.add('fix-2d');
            modeText.textContent = '2D Fix';
            accuracy.textContent = pos.eph !== null ? `±${pos.eph.toFixed(1)}m horizontal` : 'No altitude';
        } else {
            banner.classList.add('no-fix');
            modeText.textContent = pos.mode === 1 ? 'No Fix — Searching...' : 'No GPS Data';
            accuracy.textContent = `${pos.sats_visible || 0} satellites visible`;
        }
    }

    // ─── Formatting ────────────────────────────────────────────

    function formatCoord(value, type) {
        if (value === null || value === undefined) return '—';
        const abs = Math.abs(value);
        const deg = Math.floor(abs);
        const min = ((abs - deg) * 60).toFixed(4);
        const dir = type === 'lat'
            ? (value >= 0 ? 'N' : 'S')
            : (value >= 0 ? 'E' : 'W');
        return `${deg}° ${min}′ ${dir}`;
    }

    function formatNumber(n) {
        if (n >= 1000000) return (n / 1000000).toFixed(1) + 'M';
        if (n >= 1000) return (n / 1000).toFixed(1) + 'K';
        return n.toString();
    }

    function formatUptime(seconds) {
        const h = Math.floor(seconds / 3600);
        const m = Math.floor((seconds % 3600) / 60);
        const s = Math.floor(seconds % 60);
        if (h > 0) return `${h}h ${m}m`;
        if (m > 0) return `${m}m ${s}s`;
        return `${s}s`;
    }

    // ─── Map ───────────────────────────────────────────────────

    function initMap() {
        map = L.map('map', {
            center: [0, 0],
            zoom: 3,
            zoomControl: true,
            attributionControl: true,
        });

        // Dark tile layer
        L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
            attribution: '&copy; <a href="https://www.openstreetmap.org/">OSM</a> &copy; <a href="https://carto.com/">CARTO</a>',
            subdomains: 'abcd',
            maxZoom: 20,
        }).addTo(map);

        // Position marker (pulsing dot)
        const pulseIcon = L.divIcon({
            className: 'gps-pulse-marker',
            iconSize: [20, 20],
            iconAnchor: [10, 10],
            html: `
                <div style="
                    width: 14px; height: 14px;
                    background: #22d3ee;
                    border: 2px solid #fff;
                    border-radius: 50%;
                    box-shadow: 0 0 12px rgba(34, 211, 238, 0.6), 0 0 30px rgba(34, 211, 238, 0.3);
                    position: relative;
                ">
                    <div style="
                        position: absolute;
                        top: -8px; left: -8px;
                        width: 30px; height: 30px;
                        border: 2px solid rgba(34, 211, 238, 0.4);
                        border-radius: 50%;
                        animation: marker-ping 2s ease-out infinite;
                    "></div>
                </div>
            `,
        });

        positionMarker = L.marker([0, 0], { icon: pulseIcon }).addTo(map);
        positionMarker.setOpacity(0);

        // Accuracy circle
        accuracyCircle = L.circle([0, 0], {
            radius: 0,
            color: 'rgba(34, 211, 238, 0.3)',
            fillColor: 'rgba(34, 211, 238, 0.08)',
            fillOpacity: 1,
            weight: 1,
        }).addTo(map);

        // Trail polyline
        trailPolyline = L.polyline([], {
            color: '#63b3ed',
            weight: 2,
            opacity: 0.6,
            smoothFactor: 1,
        }).addTo(map);

        // Add CSS for marker animation
        const style = document.createElement('style');
        style.textContent = `
            @keyframes marker-ping {
                0% { transform: scale(1); opacity: 0.6; }
                100% { transform: scale(2.5); opacity: 0; }
            }
            .gps-pulse-marker { background: none !important; border: none !important; }
        `;
        document.head.appendChild(style);
    }

    function updateMap(pos) {
        const latlng = [pos.lat, pos.lon];

        // Update marker
        positionMarker.setLatLng(latlng);
        positionMarker.setOpacity(1);

        // Update accuracy circle
        if (pos.eph && pos.eph > 0) {
            accuracyCircle.setLatLng(latlng);
            accuracyCircle.setRadius(pos.eph);
        }

        // Add to trail
        trailPoints.push(latlng);
        if (trailPoints.length > TRAIL_MAX_POINTS) {
            trailPoints.shift();
        }
        trailPolyline.setLatLngs(trailPoints);

        // Center map on first fix or if auto-center is on
        if (!mapInitialized) {
            map.setView(latlng, MAP_DEFAULT_ZOOM);
            mapInitialized = true;
        } else if (autoCenter) {
            map.panTo(latlng, { animate: true, duration: 0.3 });
        }
    }

    // ─── Sky Plot ──────────────────────────────────────────────

    function drawSkyPlot(satellites) {
        const canvas = dom.skyPlot;
        const ctx = canvas.getContext('2d');
        const rect = canvas.getBoundingClientRect();

        // Handle DPI scaling
        const dpr = window.devicePixelRatio || 1;
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        ctx.scale(dpr, dpr);

        const w = rect.width;
        const h = rect.height;
        const cx = w / 2;
        const cy = h / 2;
        const padding = 30;
        const maxRadius = Math.min(cx, cy) - padding;

        // Clear
        ctx.clearRect(0, 0, w, h);

        // Draw elevation rings
        const elevations = [0, 30, 60, 90];
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)';
        ctx.lineWidth = 1;
        for (const el of elevations) {
            const r = maxRadius * (1 - el / 90);
            ctx.beginPath();
            ctx.arc(cx, cy, r, 0, Math.PI * 2);
            ctx.stroke();

            if (el > 0 && el < 90) {
                ctx.fillStyle = 'rgba(255, 255, 255, 0.2)';
                ctx.font = '10px Inter';
                ctx.textAlign = 'center';
                ctx.fillText(`${el}°`, cx, cy - r + 12);
            }
        }

        // Draw cardinal directions
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
        const dirs = [
            { label: 'N', angle: -90 },
            { label: 'E', angle: 0 },
            { label: 'S', angle: 90 },
            { label: 'W', angle: 180 },
        ];

        for (const dir of dirs) {
            const rad = (dir.angle * Math.PI) / 180;
            ctx.beginPath();
            ctx.moveTo(cx, cy);
            ctx.lineTo(cx + Math.cos(rad) * maxRadius, cy + Math.sin(rad) * maxRadius);
            ctx.stroke();

            // Label
            ctx.fillStyle = 'rgba(255, 255, 255, 0.35)';
            ctx.font = '600 12px Inter';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            const labelR = maxRadius + 14;
            ctx.fillText(dir.label,
                cx + Math.cos(rad) * labelR,
                cy + Math.sin(rad) * labelR
            );
        }

        // GNSS color map
        const gnssColors = {
            0: '#63b3ed',  // GPS
            1: '#34d399',  // SBAS
            2: '#a78bfa',  // Galileo
            3: '#fbbf24',  // BeiDou
            5: '#22d3ee',  // QZSS
            6: '#f87171',  // GLONASS
        };

        // Draw satellites
        for (const sat of satellites) {
            const el = sat.elevation || 0;
            const az = sat.azimuth || 0;
            const r = maxRadius * (1 - el / 90);
            const azRad = ((az - 90) * Math.PI) / 180; // North = up
            const x = cx + Math.cos(azRad) * r;
            const y = cy + Math.sin(azRad) * r;

            const color = gnssColors[sat.gnss_id] || '#64748b';
            const size = sat.used ? 7 : 5;
            const alpha = sat.used ? 1.0 : 0.5;

            // Glow for used satellites
            if (sat.used) {
                ctx.beginPath();
                ctx.arc(x, y, size + 4, 0, Math.PI * 2);
                ctx.fillStyle = color.replace(')', ', 0.15)').replace('rgb', 'rgba');
                const gradient = ctx.createRadialGradient(x, y, 0, x, y, size + 6);
                gradient.addColorStop(0, color + '33');
                gradient.addColorStop(1, 'transparent');
                ctx.fillStyle = gradient;
                ctx.fill();
            }

            // Satellite dot
            ctx.globalAlpha = alpha;
            ctx.beginPath();
            ctx.arc(x, y, size, 0, Math.PI * 2);
            ctx.fillStyle = color;
            ctx.fill();

            // PRN label
            if (sat.used || size >= 5) {
                ctx.fillStyle = 'rgba(255, 255, 255, 0.6)';
                ctx.font = '500 8px JetBrains Mono';
                ctx.textAlign = 'center';
                ctx.fillText(sat.prn.toString(), x, y - size - 4);
            }

            ctx.globalAlpha = 1.0;
        }

        // Center dot
        ctx.beginPath();
        ctx.arc(cx, cy, 3, 0, Math.PI * 2);
        ctx.fillStyle = '#22d3ee';
        ctx.fill();
    }

    // ─── Health Polling ────────────────────────────────────────

    function startHealthPolling() {
        fetchHealth();
        setInterval(fetchHealth, HEALTH_POLL_MS);
    }

    async function fetchHealth() {
        try {
            const res = await fetch('/api/health');
            if (!res.ok) return;
            const health = await res.json();

            dom.statClients.textContent = health.ws_clients || 0;
            dom.headerUptime.textContent = formatUptime(health.uptime_seconds);
        } catch (e) {
            // Ignore fetch errors
        }

        // Also fetch satellite data for sky plot
        try {
            const res = await fetch('/api/satellites');
            if (!res.ok) return;
            const data = await res.json();
            satellites = data.satellites || [];
            dom.satSummary.textContent = `${data.used || 0} used / ${data.count || 0} visible`;
            drawSkyPlot(satellites);
        } catch (e) {
            // Ignore
        }
    }

    // ─── Rate Calculation ──────────────────────────────────────

    function startRateCalculation() {
        setInterval(() => {
            const now = performance.now();
            const elapsed = (now - rateWindowStart) / 1000;
            if (elapsed >= 1) {
                currentRate = rateCounter / elapsed;
                rateCounter = 0;
                rateWindowStart = now;
            }
            dom.statRate.textContent = currentRate.toFixed(1);
            dom.headerRate.textContent = `${currentRate.toFixed(0)} Hz`;
        }, 500);
    }

    // ─── Uptime Counter ────────────────────────────────────────

    function startUptimeCounter() {
        setInterval(() => {
            const seconds = (Date.now() - startTime) / 1000;
            // Already handled by health polling for server uptime
        }, 1000);
    }

    // ─── Start ─────────────────────────────────────────────────

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();
