"""Line icons for the wealth report's cards, drawn in the report's accent colour."""

_STROKE = 'fill="none" stroke="#d4af6a" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"'

_BODIES = {
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "pin": '<path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    "ascend": '<path d="M12 20V4M6 10l6-6 6 6"/>',
    "sun": ('<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3'
            'M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>'),
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "coin": ('<ellipse cx="12" cy="6" rx="8" ry="3"/>'
             '<path d="M4 6v4c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 10v4c0 1.7 3.6 3 8 3s8-1.3 8-3v-4"/>'),
    "briefcase": ('<rect x="3" y="7" width="18" height="13" rx="2"/>'
                  '<path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M3 12h18"/>'),
    "trend": '<path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
    "gem": '<path d="M6 3h12l4 6-10 12L2 9z"/><path d="M2 9h20M9 3l3 6 3-6"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    "star": '<path d="M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.6 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/>',
}


def icon_files() -> dict[str, str]:
    """{file name: SVG source} for every icon, named the way the wealth cards refer to them."""
    return {f"icon_{name}.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" {_STROKE}>{body}</svg>'
            for name, body in _BODIES.items()}
