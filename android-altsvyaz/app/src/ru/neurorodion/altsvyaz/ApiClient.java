package ru.neurorodion.altsvyaz;

import android.util.Log;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Минимальный HTTP(S)-клиент на HttpURLConnection с read timeout.
 * Фоновые вызовы выполняет вызывающий поток; UI использует потоки.
 */
public final class ApiClient {
    private static final String TAG = "AltSvyaz.Api";
    private static final int TIMEOUT = 20000;

    private ApiClient() {}

    /**
     * Выполняет запрос к endpoint. Метод и тело задаются строкой.
     * @param method  GET / POST
     * @param jsonBody тело для POST (может быть null)
     * @param userKey значение X-User-Key (установленный случайный ключ устройства)
     * @param deviceFp значение X-Device-FP
     * @return строка ответа сервера, либо null при сетевой ошибке
     */
    public static String request(String method, String endpoint, String jsonBody,
                                 String userKey, String deviceFp) {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(Config.API_BASE + endpoint);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod(method);
            conn.setConnectTimeout(TIMEOUT);
            conn.setReadTimeout(TIMEOUT);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("X-User-Key", userKey == null ? "guest" : userKey);
            conn.setRequestProperty("X-Device-FP", deviceFp == null ? "" : deviceFp);
            if (jsonBody != null) {
                conn.setDoOutput(true);
                try (OutputStreamWriter w = new OutputStreamWriter(conn.getOutputStream(), StandardCharsets.UTF_8)) {
                    w.write(jsonBody);
                }
            }
            int code = conn.getResponseCode();
            InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
            if (is == null) {
                return "{\"ok\":false,\"error\":\"http " + code + "\"}";
            }
            StringBuilder sb = new StringBuilder();
            try (BufferedReader r = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = r.readLine()) != null) sb.append(line);
            }
            return sb.toString();
        } catch (Exception e) {
            Log.e(TAG, "request error", e);
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    /** Запрос с дополнительным заголовком X-Owner-Key (Панель создателя). */
    public static String requestWithOwner(String method, String endpoint, String jsonBody,
                                 String userKey, String deviceFp, String ownerKey) {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(Config.API_BASE + endpoint);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod(method);
            conn.setConnectTimeout(TIMEOUT);
            conn.setReadTimeout(TIMEOUT);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("X-User-Key", userKey == null ? "guest" : userKey);
            conn.setRequestProperty("X-Device-FP", deviceFp == null ? "" : deviceFp);
            conn.setRequestProperty("X-Owner-Key", ownerKey == null ? "" : ownerKey);
            if (jsonBody != null) {
                conn.setDoOutput(true);
                try (OutputStreamWriter w = new OutputStreamWriter(conn.getOutputStream(), StandardCharsets.UTF_8)) {
                    w.write(jsonBody);
                }
            }
            int code = conn.getResponseCode();
            InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
            if (is == null) {
                return "{\"ok\":false,\"error\":\"http " + code + "\"}";
            }
            StringBuilder sb = new StringBuilder();
            try (BufferedReader r = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = r.readLine()) != null) sb.append(line);
            }
            return sb.toString();
        } catch (Exception e) {
            Log.e(TAG, "owner request error", e);
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }
}