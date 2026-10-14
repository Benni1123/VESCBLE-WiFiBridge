#pragma once

#include <WebServer.h>

void sendWebAsset(WebServer *server, const char *path, const char *contentType,
				  const uint8_t *embedded, size_t embeddedLength);

#if defined(VESC_EMBED_WEB_ASSETS)
#define WEB_ASSET_FALLBACK(name) name, name##_LEN
#else
#define WEB_ASSET_FALLBACK(name) nullptr, 0
#endif

void webUiSetup();
void webUiLoop();
