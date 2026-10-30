#!/bin/sh
set -e
if [ -n "${ADVANCE_API_URL:-}" ]; then
  printf 'window.ADVANCE_API_URL = %s;\n' "\"${ADVANCE_API_URL%/}\"" > config.js
else
  printf '%s\n' 'window.ADVANCE_API_URL = "https://advance-iom8.onrender.com";' 'window.ADVANCE_BOT_INVITE_URL = "https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands";' > config.js
fi
