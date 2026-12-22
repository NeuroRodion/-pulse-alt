package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.UUID;

/**
 * SharedPreferences: локальное хранение идентификации устройства,
 * @username, имени и статуса PRO.
 */
public final class Prefs {
    private static final String NAME = "altsvyaz_prefs";
    private static final String KEY_USER_KEY = "user_key";
    private static final String KEY_DEVICE_FP = "device_fp";
    private static final String KEY_USERNAME = "username";
    private static final String KEY_DISPLAY = "display_name";
    private static final String KEY_ONBOARDED = "onboarded";
    private static final String KEY_AGE_OK = "age_ok";
    private static final String KEY_AUTH_VERIFIED = "auth_verified";
    private static final String KEY_EMAIL = "email";
    private static final String KEY_SESSION_TOKEN = "session_token";
    private static final String KEY_PROFILE_IS_PRO = "profile_is_pro";

    private Prefs() {}

    public static SharedPreferences sp(Context c) {
        return c.getSharedPreferences(NAME, Context.MODE_PRIVATE);
    }

    public static String userKey(Context c) {
        SharedPreferences sp = sp(c);
        String k = sp.getString(KEY_USER_KEY, "");
        if (k.isEmpty()) {
            k = "u_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16);
            sp.edit().putString(KEY_USER_KEY, k).apply();
        }
        return k;
    }

    public static String deviceFp(Context c) {
        SharedPreferences sp = sp(c);
        String fp = sp.getString(KEY_DEVICE_FP, "");
        if (fp.isEmpty()) {
            fp = "altsvyaz_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16);
            sp.edit().putString(KEY_DEVICE_FP, fp).apply();
        }
        return fp;
    }

    public static String username(Context c) {
        return sp(c).getString(KEY_USERNAME, "");
    }

    public static void setUsername(Context c, String u) {
        sp(c).edit().putString(KEY_USERNAME, u).apply();
    }

    public static String displayName(Context c) {
        return sp(c).getString(KEY_DISPLAY, "");
    }

    public static void setDisplayName(Context c, String n) {
        sp(c).edit().putString(KEY_DISPLAY, n).apply();
    }

    public static boolean onboarded(Context c) {
        return sp(c).getBoolean(KEY_ONBOARDED, false);
    }

    public static void setOnboarded(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_ONBOARDED, v).apply();
    }

    public static boolean ageOk(Context c) {
        return sp(c).getBoolean(KEY_AGE_OK, false);
    }

    public static void setAgeOk(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_AGE_OK, v).apply();
    }

    public static boolean authVerified(Context c) {
        return sp(c).getBoolean(KEY_AUTH_VERIFIED, false);
    }

    public static void setAuthVerified(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_AUTH_VERIFIED, v).apply();
    }

    public static String email(Context c) {
        return sp(c).getString(KEY_EMAIL, "");
    }

    public static void setEmail(Context c, String e) {
        sp(c).edit().putString(KEY_EMAIL, e == null ? "" : e).apply();
    }

    public static String sessionToken(Context c) {
        return sp(c).getString(KEY_SESSION_TOKEN, "");
    }

    public static void setSessionToken(Context c, String t) {
        sp(c).edit().putString(KEY_SESSION_TOKEN, t == null ? "" : t).apply();
    }

    public static boolean profileIsPro(Context c) {
        return sp(c).getBoolean(KEY_PROFILE_IS_PRO, false);
    }

    public static void setProfileIsPro(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_PROFILE_IS_PRO, v).apply();
    }

    private static final String KEY_SHOW_BATTERY = "show_battery";

    public static boolean showBattery(Context c) {
        return sp(c).getBoolean(KEY_SHOW_BATTERY, true);
    }

    public static void setShowBattery(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_SHOW_BATTERY, v).apply();
    }

    private static final String KEY_ENC_BANNER = "enc_banner_shown";

    public static boolean encBannerShown(Context c) {
        return sp(c).getBoolean(KEY_ENC_BANNER, false);
    }

    public static void setEncBannerShown(Context c, boolean v) {
        sp(c).edit().putBoolean(KEY_ENC_BANNER, v).apply();
    }
}