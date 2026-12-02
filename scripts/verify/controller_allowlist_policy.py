#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations


CONTROLLER_ROUTE_POLICY = {
    "frontend_api.py": {
        "/api/login": {"type": "json", "auth": "public", "csrf": False, "methods": {"POST"}, "cors": "*"},
        "/api/logout": {"type": "json", "auth": "public", "csrf": False, "methods": {"POST"}, "cors": "*"},
        "/api/session/get": {"type": "json", "auth": "public", "csrf": False, "methods": {"POST"}, "cors": "*"},
    },
}

