package ru.neurorodion.altsvyaz;

import android.content.Context;

import org.json.JSONObject;

/**
 * Фоновая сетевая задача: выполняет запрос в другом потоке и вызывает
 * колбэк в главном (UI) потоке.
 */
public final class Net {
    public interface Callback {
        void onResult(JSONObject json, boolean ok);
    }

    private Net() {}

    public static void post(final Context context, final String endpoint, final String body,
                            final Callback cb) {
        final String uk = Prefs.userKey(context);
        final String fp = Prefs.deviceFp(context);
        new Thread(() -> {
            String raw = ApiClient.request("POST", endpoint, body, uk, fp);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) context).runOnUiThread(() -> {
                if (cb != null) cb.onResult(o, ok);
            });
        }).start();
    }

    public static void get(final Context context, final String endpoint, final Callback cb) {
        final String uk = Prefs.userKey(context);
        final String fp = Prefs.deviceFp(context);
        new Thread(() -> {
            String raw = ApiClient.request("GET", endpoint, null, uk, fp);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) context).runOnUiThread(() -> {
                if (cb != null) cb.onResult(o, ok);
            });
        }).start();
    }

    /** GET с мастер-ключом создателя (X-Owner-Key). */
    public static void getOwner(final Context context, final String endpoint, final String ownerKey,
                                final Callback cb) {
        final String uk = Prefs.userKey(context);
        final String fp = Prefs.deviceFp(context);
        new Thread(() -> {
            String raw = ApiClient.requestWithOwner("GET", endpoint, null, uk, fp, ownerKey);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) context).runOnUiThread(() -> {
                if (cb != null) cb.onResult(o, ok);
            });
        }).start();
    }

    /** POST с мастер-ключом создателя (X-Owner-Key). */
    public static void postOwner(final Context context, final String endpoint, final String body,
                                 final String ownerKey, final Callback cb) {
        final String uk = Prefs.userKey(context);
        final String fp = Prefs.deviceFp(context);
        new Thread(() -> {
            String raw = ApiClient.requestWithOwner("POST", endpoint, body, uk, fp, ownerKey);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) context).runOnUiThread(() -> {
                if (cb != null) cb.onResult(o, ok);
            });
        }).start();
    }
}