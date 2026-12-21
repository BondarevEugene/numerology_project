"use strict";
const firstZone = document.querySelector('input[data-start-zone="1"]');
if (firstZone && firstZone.value === "UTC") {
    try {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        if (/^[A-Za-z][A-Za-z_+-]*(?:\/[A-Za-z0-9_+-]+)+$/.test(zone) && zone.length <= 100) {
            firstZone.value = zone;
        }
    } catch {
        // UTC remains a usable fallback; the user may edit it before saving.
    }
}
