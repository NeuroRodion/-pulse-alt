import os
import sys

flag = sys.argv[1]  # 'true' or 'false'
out = sys.argv[2]

content = (
    "package ru.neurorodion.altsvyaz;\n"
    "\n"
    "public final class Config {\n"
    "    private Config() {}\n"
    "    public static final String API_BASE = "
    '"https://bot-1797772602-2575-neurorodion-dev.bothost.tech";\n'
    "    public static final boolean RUSTORE_BUILD = " + flag + ";\n"
    "    public static boolean isRuStore() { return RUSTORE_BUILD; }\n"
    "}\n"
)
with open(out, "w", encoding="ascii") as f:
    f.write(content)
print("Config.java written:", out, "RUSTORE_BUILD=", flag)