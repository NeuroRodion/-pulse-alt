package ru.neurorodion.altsvyaz;

import android.text.TextUtils;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Парсинг ответов сервера и формирование тел запросов.
 */
public final class Json {
    private Json() {}

    public static JSONObject obj(String raw) {
        if (TextUtils.isEmpty(raw)) return new JSONObject();
        try {
            return new JSONObject(raw);
        } catch (JSONException e) {
            return new JSONObject();
        }
    }

    public static String safeGet(JSONObject o, String key) {
        if (o == null) return "";
        return o.optString(key, "");
    }

    public static boolean bool(JSONObject o, String key) {
        return o.optBoolean(key, false);
    }

    public static String makeBody(String key1, String val1) {
        try {
            JSONObject o = new JSONObject().put(key1, val1);
            return o.toString();
        } catch (JSONException e) {
            return "{}";
        }
    }

    public static String makeBody2(String k1, String v1, String k2, String v2) {
        try {
            return new JSONObject().put(k1, v1).put(k2, v2).toString();
        } catch (JSONException e) {
            return "{}";
        }
    }

    public static String makeBody3(String k1, String v1, String k2, String v2,
                                   String k3, String v3) {
        try {
            return new JSONObject().put(k1, v1).put(k2, v2).put(k3, v3).toString();
        } catch (JSONException e) {
            return "{}";
        }
    }

    public static String makeBody4(String k1, String v1, String k2, String v2,
                                   String k3, String v3, String k4, String v4) {
        try {
            return new JSONObject().put(k1, v1).put(k2, v2).put(k3, v3).put(k4, v4).toString();
        } catch (JSONException e) {
            return "{}";
        }
    }
}