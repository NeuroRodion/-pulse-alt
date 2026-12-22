package ru.neurorodion.altsvyaz;

import android.app.AlertDialog;
import android.content.Intent;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.GradientDrawable;
import android.speech.RecognizerIntent;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.AlphaAnimation;
import android.view.animation.Animation;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.FrameLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Р’РєР»Р°РґРєР° В«Р§Р°С‚С‹В» (Truba / Telegram, РґРІСѓС…СЌРєСЂР°РЅРЅР°СЏ Р°СЂС…РёС‚РµРєС‚СѓСЂР°).
 *
 * Р­РєСЂР°РЅ 1 вЂ” СЃРїРёСЃРѕРє С‡Р°С‚РѕРІ (РіР»Р°РІРЅС‹Р№): Р±РµР»Р°СЏ С‡РёСЃС‚Р°СЏ С€Р°РїРєР° 56dp СЃ Р·Р°РіРѕР»РѕРІРєРѕРј В«Р§Р°С‚С‹В»
 * Рё РІРµРєС‚РѕСЂРЅРѕР№ Р»СѓРїРѕР№ СЃРїСЂР°РІР° (РїРѕР»Рµ РїРѕРёСЃРєР° СЃРєСЂС‹С‚Рѕ Рё РѕС‚РєСЂС‹РІР°РµС‚СЃСЏ С‚РѕР»СЊРєРѕ РїРѕ РЅР°Р¶Р°С‚РёСЋ РЅР°
 * Р»СѓРїСѓ, Р±РµР· Р°РІС‚Рѕ-РєР»Р°РІРёР°С‚СѓСЂС‹ Рё Р±РѕР»СЊС€РѕР№ РєРЅРѕРїРєРё В«РќР°Р№С‚РёВ»), РєРѕРјРїР°РєС‚РЅС‹Рµ РїРёР»СЋР»Рё-С„РёР»СЊС‚СЂС‹
 * (Р’СЃРµ / Р›РёС‡РЅС‹Рµ / РљР°РЅР°Р»С‹ / РћР±С‰РёР№ С‡Р°С‚), РЅРёР¶Рµ С‡РёСЃС‚С‹Р№ СЃРїРёСЃРѕРє СЃС‚СЂРѕРє (68dp): Р·Р°РєСЂРµРїР»С‘РЅРЅС‹Р№
 * РєР°РЅР°Р» В«РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚РёВ» СЃ СЃРёРЅРµР№ РіР°Р»РѕС‡РєРѕР№, Р·Р°С‚РµРј В«РћР±С‰РёР№ С‡Р°С‚В», Р·Р°С‚РµРј РІСЃРµ Р»РёС‡РЅС‹Рµ
 * РґРёР°Р»РѕРіРё Рё РїРѕР»СЊР·РѕРІР°С‚РµР»Рё СЃ СЃРµСЂРІРµСЂР° вЂ” С‡С‚РѕР±С‹ СЃРїРёСЃРѕРє РЅРёРєРѕРіРґР° РЅРµ Р±С‹Р» РїСѓСЃС‚С‹Рј.
 *
 * Р­РєСЂР°РЅ 2 вЂ” РїРѕР»РЅРѕСЌРєСЂР°РЅРЅР°СЏ РїРµСЂРµРїРёСЃРєР°: СЃРєСЂС‹РІР°СЋС‚СЃСЏ РїРёР»СЋР»Рё Рё РЅРёР¶РЅСЏСЏ РїР°РЅРµР»СЊ РІРєР»Р°РґРѕРє, СЃРІРµСЂС…Сѓ
 * Р±РµР»Р°СЏ С€Р°РїРєР° РґРёР°Р»РѕРіР° 56dp (РєРЅРѕРїРєР° в†ђ, РєСЂСѓРіР»Р°СЏ Р°РІР°С‚Р°СЂРєР° 38dp, РЅР°Р·РІР°РЅРёРµ + СЃС‚Р°С‚СѓСЃ
 * В«рџ”’ AES-256-GCM + TLSВ», РєРЅРѕРїРєР° РјРµРЅСЋ/Р¶Р°Р»РѕР±С‹), РІСЃСЏ РІС‹СЃРѕС‚Р° РѕС‚РґР°РЅР° Р»РµРЅС‚Рµ РїСѓР·С‹СЂРµР№ РЅР°
 * #EDF2F7, РІРЅРёР·Сѓ РєРѕРјРїР°РєС‚РЅР°СЏ РїР°РЅРµР»СЊ РІРІРѕРґР° 46dp (РЎРѕРѕР±С‰РµРЅРёРµ, РјРёРєСЂРѕС„РѕРЅ, СЃРёРЅСЏСЏ РєРЅРѕРїРєР°).
 */
public class ChatsPanel extends BasePanel {

    private final String userKey;
    private final String deviceFp;
    private final Context appCtx;

    // РџСѓСЃС‚РѕР№ РєР»РёРє-Р»РёСЃС‚РµРЅРµСЂ РїРѕ СѓРјРѕР»С‡Р°РЅРёСЋ; MainActivity РїРѕРґРїРёСЃС‹РІР°РµС‚ СЂРµР°Р»СЊРЅС‹Р№.
    private OnChatVisibilityChanged onChatVisibilityChanged = v -> { };
    public interface OnChatVisibilityChanged {
        void onChanged(boolean bottomVisible);
    }

    private List<String[]> friends = new ArrayList<>();   // {user_key, nick, code}
    private List<String[]> people = new ArrayList<>();    // {user_key, nick, code}
    private List<String[]> messages = new ArrayList<>();  // {nick,text,mine,id,created}
    private List<String[]> channels = new ArrayList<>();  // {id, title, description, owner_key}

    // РІС‹Р±РѕСЂ / В«РР·Рј.В» СЂРµР¶РёРј
    private boolean deleteMode = false;
    private final java.util.Set<String> selectedKeys = new java.util.HashSet<>();
    private TextView editToggleBtn;
    private TextView countText;
    private LinearLayout actionBar;
    private TextView actionReadAll;
    private TextView actionDelete;

    // BottomSheet В«РЎРѕР·РґР°С‚СЊВ»
    private FrameLayout sheetBackdrop;
    private LinearLayout sheetCard;
    private TextView sheetClose;

    // СЃС‚Р°С‚СѓСЃ РѕРЅР»Р°Р№РЅ СЃРѕР±РµСЃРµРґРЅРёРєРѕРІ
    private final java.util.Map<String, long[]> peerStats = new java.util.HashMap<>();
    private final java.util.Map<String, Boolean> peerTyping = new java.util.HashMap<>();
    private final java.util.Map<String, Boolean> peerOnlineOverride = new java.util.HashMap<>();

    // СЃС‚Р°С‚СѓСЃ СЃРѕР±РµСЃРµРґРЅРёРєР° РІ РѕС‚РєСЂС‹С‚РѕРј РґРёР°Р»РѕРіРµ
    private String currentChatPeerCode = "";
    private String currentChatPeerName = "";
    private boolean currentChatPeerOnline = false;
    private long currentChatPeerLastSeen = 0;
    private boolean currentChatPeerTyping = false;
    private int currentChatPeerBattery = -1;
    private TextView headerStatusTv;
    private LinearLayout headerBatteryBadge;
    private TextView headerStatusBattery;

    private static final long REFRESH_INTERVAL_MS = 8000;
    private Runnable refreshTick = null;

    private LinearLayout contentArea;
    private LinearLayout listScreen;
    private LinearLayout chatScreen;

    // Р­РєСЂР°РЅ 2 (РїРµСЂРµРїРёСЃРєР°)
    private String openCode = "";
    private String currentChannel = "friends"; // friends(dm) | public
    private boolean chatOpen = false;

    private ListView chatList;
    private LinearLayout chatHeaderBox;

    // СЌРєСЂР°РЅ 1
    private TextView pillAll, pillFriends, pillPublic, pillChannels;
    private int filter = 0; // 0 РІСЃРµ, 1 Р»РёС‡РЅС‹Рµ, 2 РєР°РЅР°Р»С‹, 3 РѕР±С‰РёР№
    private EditText searchField;
    private LinearLayout searchBar;
    private View searchToggle;

    // РіРѕР»РѕСЃРѕРІРѕР№ РІРІРѕРґ
    private ListView voiceList;
    private String voiceCode;
    private boolean voiceIsPublic;

    private static final int REQ_VOICE_CHAT = 1002;

    // Р”РёР·Р°Р№РЅ Truba
    private static final int HEADER_WHITE = 0xFFFFFFFF;      // #FFFFFF
    private static final int HEADER_TITLE = 0xFF111827;      // #111827
    private static final int SEARCH_BG   = 0xFFEBEDF0;       // #EBEDF0
    private static final int CHAT_BG     = 0xFFEDF2F7;       // #EDF2F7
    private static final int BUBBLE_IN   = 0xFFFFFFFF;       // #FFFFFF
    private static final int BUBBLE_OUT  = 0xFFD9EEFF;       // #D9EEFF
    private static final int ACCENT      = 0xFF2563EB;       // #2563EB
    private static final int GRAY_TEXT   = 0xFF4B5563;       // #4B5563
    private static final int TIME_TEXT   = 0xFF9CA3AF;       // #9CA3AF

    public ChatsPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        this.appCtx = context;
        build();
    }

    public void setOnChatVisibilityChanged(OnChatVisibilityChanged cb) {
        this.onChatVisibilityChanged = cb != null ? cb : v -> { };
    }

    /** true, РµСЃР»Рё РѕС‚РєСЂС‹С‚ РїРѕР»РЅРѕСЌРєСЂР°РЅРЅС‹Р№ С‡Р°С‚ (РЅСѓР¶РЅРѕ РґР»СЏ СЃРёСЃС‚РµРјРЅРѕР№ РєРЅРѕРїРєРё РќР°Р·Р°Рґ). */
    public boolean isChatOpen() {
        return chatOpen;
    }

    // ======== Р¤РѕСЂРјР°С‚РёСЂРѕРІР°РЅРёРµ РїРѕСЃР»РµРґРЅРµРіРѕ Р·Р°С…РѕРґР° ========
    private String formatLastSeen(boolean isOnline, long lastSeenSec) {
        if (isOnline) return "РІ СЃРµС‚Рё";
        if (lastSeenSec <= 0) return "вЂ”";
        long now = System.currentTimeMillis() / 1000L;
        long diff = now - lastSeenSec;
        if (diff < 120) return "Р±С‹Р»(Р°) С‚РѕР»СЊРєРѕ С‡С‚Рѕ";
        if (diff < 3600) return "Р±С‹Р»(Р°) " + (diff / 60) + " РјРёРЅ РЅР°Р·Р°Рґ";
        java.util.Calendar cal = java.util.Calendar.getInstance();
        cal.setTimeInMillis(lastSeenSec * 1000L);
        java.util.Calendar today = java.util.Calendar.getInstance();
        java.util.Calendar yesterday = java.util.Calendar.getInstance();
        yesterday.add(java.util.Calendar.DAY_OF_YEAR, -1);
        if (cal.get(java.util.Calendar.YEAR) == today.get(java.util.Calendar.YEAR)
                && cal.get(java.util.Calendar.DAY_OF_YEAR) == today.get(java.util.Calendar.DAY_OF_YEAR)) {
            return "Р±С‹Р»(Р°) СЃРµРіРѕРґРЅСЏ РІ " + String.format(java.util.Locale.getDefault(), "%02d:%02d",
                    cal.get(java.util.Calendar.HOUR_OF_DAY), cal.get(java.util.Calendar.MINUTE));
        }
        if (cal.get(java.util.Calendar.YEAR) == yesterday.get(java.util.Calendar.YEAR)
                && cal.get(java.util.Calendar.DAY_OF_YEAR) == yesterday.get(java.util.Calendar.DAY_OF_YEAR)) {
            return "Р±С‹Р»(Р°) РІС‡РµСЂР° РІ " + String.format(java.util.Locale.getDefault(), "%02d:%02d",
                    cal.get(java.util.Calendar.HOUR_OF_DAY), cal.get(java.util.Calendar.MINUTE));
        }
        java.text.SimpleDateFormat fmt = new java.text.SimpleDateFormat("d MMM, HH:mm",
                java.util.Locale.getDefault());
        return "Р±С‹Р»(Р°) " + fmt.format(new java.util.Date(lastSeenSec * 1000L));
    }

    private int statusColor(boolean isOnline) {
        return isOnline ? ACCENT : 0xFF6B7280;
    }

    // ======== Ping / offline / battery ========
    private int readBatteryPct() {
        try {
            if (!Prefs.showBattery(appCtx)) return -1;
            android.os.BatteryManager bm = (android.os.BatteryManager) appCtx.getSystemService(android.content.Context.BATTERY_SERVICE);
            if (bm != null) {
                int pct = bm.getIntProperty(android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY);
                if (pct >= 0) return pct;
            }
            android.content.Intent bi = appCtx.registerReceiver(null, new android.content.IntentFilter(android.content.Intent.ACTION_BATTERY_CHANGED));
            if (bi == null) return -1;
            int level = bi.getIntExtra(android.os.BatteryManager.EXTRA_LEVEL, -1);
            int scale = bi.getIntExtra(android.os.BatteryManager.EXTRA_SCALE, -1);
            if (scale <= 0) return -1;
            return Math.round(level * 100.0f / scale);
        } catch (Throwable t) { return -1; }
    }

    public void sendPing() {
        int batt = readBatteryPct();
        String body = "{\"battery_pct\":" + batt + "}";
        Net.post(appCtx, "/api/chat/ping", body, (o, ok) -> { });
    }

    private void sendTypingPing(String chatKey) {
        if (chatKey == null || chatKey.isEmpty()) return;
        String body = "{\"typing_to\":\"" + chatKey.replace("\"", "\\\"") + "\",\"battery_pct\":" + readBatteryPct() + "}";
        Net.post(appCtx, "/api/chat/ping", body, (o, ok) -> { });
    }

    public void sendOfflinePing() {
        new Thread(() -> {
            try {
                ApiClient.request("POST", "/api/chat/offline", "{}", Prefs.userKey(appCtx), Prefs.deviceFp(appCtx));
            } catch (Throwable ignored) { }
        }).start();
    }

    private void startRefreshLoop() {
        stopRefreshLoop();
        refreshTick = new Runnable() {
            @Override public void run() {
                if (chatOpen || root.getParent() == null) { scheduleNext(); return; }
                loadPeopleData();
                scheduleNext();
            }
            private void scheduleNext() {
                root.postDelayed(this, REFRESH_INTERVAL_MS);
            }
        };
        root.postDelayed(refreshTick, REFRESH_INTERVAL_MS);
    }

    private void stopRefreshLoop() {
        if (refreshTick != null) {
            root.removeCallbacks(refreshTick);
            refreshTick = null;
        }
    }

    @Override
    public View getView() { return root; }

    private void build() {
        root.removeAllViews();
        root.setBackgroundColor(HEADER_WHITE);

        // ======== Р­РєСЂР°РЅ 1: С€Р°РїРєР° СЃРїРёСЃРєР° С‡Р°С‚РѕРІ (56dp) ========
        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        int headerH = Ui.dp(ctx, 56);
        header.setLayoutParams(new LinearLayout.LayoutParams(W, headerH));
        header.setPadding(Ui.dp(ctx,12), 0, Ui.dp(ctx,8), 0);

        // РЎР»РµРІР°: СЃРёРЅСЏСЏ РєРЅРѕРїРєР° В«РР·Рј.В» / В«РћС‚РјРµРЅР°В»
        editToggleBtn = new TextView(ctx);
        editToggleBtn.setText("РР·Рј.");
        editToggleBtn.setTextSize(16);
        editToggleBtn.setTextColor(ACCENT);
        editToggleBtn.setTypeface(Typeface.DEFAULT_BOLD);
        editToggleBtn.setPadding(Ui.dp(ctx,4), Ui.dp(ctx,10), Ui.dp(ctx,10), Ui.dp(ctx,10));
        editToggleBtn.setClickable(true);
        editToggleBtn.setOnClickListener(v -> toggleDeleteMode());
        header.addView(editToggleBtn);

        // РџРѕ С†РµРЅС‚СЂСѓ: Р·Р°РіРѕР»РѕРІРѕРє РёР»Рё СЃС‡С‘С‚С‡РёРє
        countText = new TextView(ctx);
        countText.setText("Р§Р°С‚С‹");
        countText.setTextSize(18);
        countText.setTextColor(HEADER_TITLE);
        countText.setTypeface(Typeface.DEFAULT_BOLD);
        countText.setIncludeFontPadding(false);
        countText.setGravity(Gravity.CENTER);
        header.addView(countText, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        // РЎРїСЂР°РІР°: Р»СѓРїР° (РїРѕРёСЃРє) + РєР°СЂР°РЅРґР°С€ РІ РєРІР°РґСЂР°С‚Рµ (СЃРѕР·РґР°РЅРёРµ)
        IconView mag = new IconView(ctx, IconView.SEARCH, 20);
        mag.setColor(HEADER_TITLE);
        mag.setPadding(Ui.dp(ctx,8), Ui.dp(ctx,8), Ui.dp(ctx,8), Ui.dp(ctx,8));
        mag.setOnClickListener(v -> toggleSearch());
        header.addView(mag);
        searchToggle = mag;

        IconView pencil = new IconView(ctx, IconView.PENCIL, 20);
        pencil.setColor(HEADER_TITLE);
        pencil.setPadding(Ui.dp(ctx,8), Ui.dp(ctx,8), Ui.dp(ctx,4), Ui.dp(ctx,8));
        pencil.setOnClickListener(v -> showCreateSheet());
        header.addView(pencil);
        root.addView(header);

        // РџР°РЅРµР»СЊ РґРµР№СЃС‚РІРёР№ РІ СЂРµР¶РёРјРµ РІС‹Р±РѕСЂР° (РџСЂРѕС‡РёС‚Р°С‚СЊ РІСЃРµ / РЈРґР°Р»РёС‚СЊ)
        actionBar = Ui.row(ctx);
        actionBar.setBackgroundColor(HEADER_WHITE);
        actionBar.setVisibility(View.GONE);
        actionBar.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,8));
        actionBar.setLayoutParams(new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        actionReadAll = new TextView(ctx);
        actionReadAll.setText("РџСЂРѕС‡РёС‚Р°С‚СЊ РІСЃРµ");
        actionReadAll.setTextSize(14);
        actionReadAll.setTextColor(ACCENT);
        actionReadAll.setTypeface(Typeface.DEFAULT_BOLD);
        actionReadAll.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
        actionReadAll.setOnClickListener(v -> markAllRead());
        actionBar.addView(actionReadAll);
        actionDelete = new TextView(ctx);
        actionDelete.setText("РЈРґР°Р»РёС‚СЊ");
        actionDelete.setTextSize(14);
        actionDelete.setTextColor(0xFFDC2626);
        actionDelete.setTypeface(Typeface.DEFAULT_BOLD);
        actionDelete.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
        actionDelete.setOnClickListener(v -> deleteSelected());
        actionBar.addView(actionDelete);
        root.addView(actionBar);

        // РЎРєСЂС‹С‚РѕРµ РїРѕР»Рµ РїРѕРёСЃРєР° (СЂР°СЃРєСЂС‹РІР°РµС‚СЃСЏ Р»СѓРїРѕР№, Р±РµР· РѕРіСЂРѕРјРЅРѕР№ РєРЅРѕРїРєРё В«РќР°Р№С‚РёВ»).
        searchBar = Ui.row(ctx);
        searchBar.setVisibility(View.GONE);
        searchBar.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,4), Ui.dp(ctx,16), Ui.dp(ctx,4));
        LinearLayout.LayoutParams sblp = new LinearLayout.LayoutParams(W, Ui.dp(ctx,40));
        searchBar.setLayoutParams(sblp);
        searchField = new EditText(ctx);
        searchField.setHint("РџРѕРёСЃРє РїРѕ @usernameвЂ¦");
        searchField.setHintTextColor(Ui.TEXT3);
        searchField.setTextColor(Ui.TEXT1);
        searchField.setTextSize(14);
        searchField.setSingleLine(true);
        searchField.setBackground(Ui.round(ctx, SEARCH_BG, 18));
        searchField.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,6), Ui.dp(ctx,14), Ui.dp(ctx,6));
        // Р—Р°РїСЂРµС‚ Р°РІС‚Рѕ-РєР»Р°РІРёР°С‚СѓСЂС‹ РїСЂРё РѕС‚РєСЂС‹С‚РёРё: С„РѕРєСѓСЃ Р±РµСЂС‘С‚СЃСЏ С‚РѕР»СЊРєРѕ РїРѕ РЅР°Р¶Р°С‚РёСЋ РЅР° РїРѕР»Рµ.
        searchField.setFocusable(true);
        searchField.setFocusableInTouchMode(false);
        searchField.setInputType(android.text.InputType.TYPE_CLASS_TEXT);
        searchField.setOnEditorActionListener((v, actionId, event) -> {
            String q = searchField.getText().toString().trim();
            if (q.isEmpty()) { relistPeople(); return true; }
            searchPeople(q);
            hideKeyboard();
            return true;
        });
        searchBar.addView(searchField, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f));
        TextView clear = new TextView(ctx);
        clear.setText("вњ•");
        clear.setTextSize(16);
        clear.setTextColor(Ui.TEXT3);
        clear.setGravity(Gravity.CENTER);
        clear.setPadding(Ui.dp(ctx,12), 0, 0, 0);
        clear.setOnClickListener(v -> { searchField.setText(""); relistPeople(); });
        searchBar.addView(clear);
        root.addView(searchBar);

        // РџРёР»СЋР»Рё-С„РёР»СЊС‚СЂС‹ (Р’СЃРµ / Р›РёС‡РЅС‹Рµ / РљР°РЅР°Р»С‹ / РћР±С‰РёР№ С‡Р°С‚, 32dp, 13sp)
        HorizontalScrollView pillRow = new HorizontalScrollView(ctx);
        pillRow.setHorizontalScrollBarEnabled(false);
        pillRow.setBackgroundColor(HEADER_WHITE);
        LinearLayout pills = new LinearLayout(ctx);
        pills.setOrientation(LinearLayout.HORIZONTAL);
        pills.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,2), Ui.dp(ctx,12), Ui.dp(ctx,6));

        pillAll = filterPill("Р’СЃРµ", 0);
        pillFriends = filterPill("Р›РёС‡РЅС‹Рµ", 1);
        pillChannels = filterPill("РљР°РЅР°Р»С‹", 2);
        pillPublic = filterPill("РћР±С‰РёР№ С‡Р°С‚", 3);
        pills.addView(pillAll, fpLp());
        pills.addView(pillFriends, fpLp());
        pills.addView(pillChannels, fpLp());
        pills.addView(pillPublic, fpLp());

        pillRow.addView(pills, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(pillRow);

        // РљРѕРЅС‚РµР№РЅРµСЂ РґРІСѓС… СЌРєСЂР°РЅРѕРІ
        contentArea = new LinearLayout(ctx);
        contentArea.setOrientation(LinearLayout.VERTICAL);
        contentArea.setBackgroundColor(CHAT_BG);
        root.addView(contentArea, params(1f));

        buildListScreen();
        buildChatScreen();
        buildCreateSheet();

        paintPills();
        applyFilter();
        loadPeopleData();
        startRefreshLoop();
    }

    // ======== Р РµР¶РёРј РІС‹Р±РѕСЂР° (РР·Рј. / РћС‚РјРµРЅР°) ========
    private void toggleDeleteMode() {
        deleteMode = !deleteMode;
        selectedKeys.clear();
        updateDeleteModeUi();
        if (listScreen.getParent() != null) relistPeople();
    }

    private void updateDeleteModeUi() {
        if (editToggleBtn != null) editToggleBtn.setText(deleteMode ? "РћС‚РјРµРЅР°" : "РР·Рј.");
        if (countText != null) countText.setText(deleteMode ? (selectedKeys.size() + " РІС‹Р±СЂР°РЅРѕ") : "Р§Р°С‚С‹");
        if (actionBar != null) actionBar.setVisibility(deleteMode ? View.VISIBLE : View.GONE);
    }

    private void markAllRead() {
        Toast.makeText(appCtx, "Р’СЃРµ РґРёР°Р»РѕРіРё РїСЂРѕС‡РёС‚Р°РЅС‹", Toast.LENGTH_SHORT).show();
        exitDeleteMode();
    }

    private void deleteSelected() {
        if (selectedKeys.isEmpty()) {
            Toast.makeText(appCtx, "Р’С‹Р±РµСЂРёС‚Рµ РґРёР°Р»РѕРіРё", Toast.LENGTH_SHORT).show();
            return;
        }
        for (String k : new java.util.ArrayList<>(selectedKeys)) {
            friends.removeIf(f -> f[0].equals(k));
            people.removeIf(p -> p[0].equals(k));
        }
        selectedKeys.clear();
        Toast.makeText(appCtx, "Р”РёР°Р»РѕРіРё СѓРґР°Р»РµРЅС‹", Toast.LENGTH_SHORT).show();
        exitDeleteMode();
        if (listScreen.getParent() != null) relistPeople();
    }

    private void exitDeleteMode() {
        deleteMode = false;
        selectedKeys.clear();
        updateDeleteModeUi();
        if (listScreen.getParent() != null) relistPeople();
    }

    private void toggleSelection(String key) {
        if (selectedKeys.contains(key)) selectedKeys.remove(key);
        else selectedKeys.add(key);
        if (countText != null) countText.setText(selectedKeys.size() + " РІС‹Р±СЂР°РЅРѕ");
    }

    // ======== BottomSheet В«РЎРѕР·РґР°С‚СЊВ» ========
    private void buildCreateSheet() {
        sheetBackdrop = new FrameLayout(ctx);
        sheetBackdrop.setBackgroundColor(0x66000000);
        sheetBackdrop.setVisibility(View.GONE);
        sheetBackdrop.setClickable(true);
        sheetBackdrop.setOnClickListener(v -> hideCreateSheet());

        sheetCard = Ui.col(ctx);
        sheetCard.setBackground(Ui.round(ctx, HEADER_WHITE, 24));
        sheetCard.setElevation(Ui.dp(ctx, 12));
        sheetCard.setPadding(Ui.dp(ctx, 18), Ui.dp(ctx, 14), Ui.dp(ctx, 18), Ui.dp(ctx, 16));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cardLp.setMargins(0, 0, 0, 0);
        sheetCard.setLayoutParams(cardLp);

        LinearLayout sheetHeader = Ui.row(ctx);
        sheetHeader.setBackgroundColor(HEADER_WHITE);
        TextView sheetTitleTv = new TextView(ctx);
        sheetTitleTv.setText("РЎРѕР·РґР°С‚СЊ");
        sheetTitleTv.setTextSize(20);
        sheetTitleTv.setTextColor(HEADER_TITLE);
        sheetTitleTv.setTypeface(Typeface.DEFAULT_BOLD);
        sheetHeader.addView(sheetTitleTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        sheetClose = new TextView(ctx);
        sheetClose.setText("вњ•");
        sheetClose.setTextSize(18);
        sheetClose.setTextColor(GRAY_TEXT);
        sheetClose.setGravity(Gravity.CENTER);
        int closeSize = Ui.dp(ctx, 36);
        sheetClose.setLayoutParams(new LinearLayout.LayoutParams(closeSize, closeSize));
        sheetClose.setClickable(true);
        sheetClose.setOnClickListener(v -> hideCreateSheet());
        sheetHeader.addView(sheetClose);
        sheetCard.addView(sheetHeader);

        sheetCard.addView(createSheetCard(IconView.CHAT, "РќРѕРІС‹Р№ С‡Р°С‚",
                "РќР°С‡РЅРёС‚Рµ РЅРѕРІСѓСЋ РїРµСЂРµРїРёСЃРєСѓ", () -> { hideCreateSheet(); startNewChat(); }));
        sheetCard.addView(createSheetCard(IconView.CHAT, "РЎРѕР·РґР°С‚СЊ РіСЂСѓРїРїСѓ",
                "РћР±С‰Р°Р№С‚РµСЃСЊ СЃ РґСЂСѓР·СЊСЏРјРё РІ РѕРґРЅРѕР№ РєРѕРјРЅР°С‚Рµ", () -> { hideCreateSheet(); startGroupChat(); }));
        sheetCard.addView(createSheetCard(IconView.NEWSCAPE, "РЎРѕР·РґР°С‚СЊ РєР°РЅР°Р»",
                "Р”РµР»РёС‚РµСЃСЊ РЅРѕРІРѕСЃС‚СЏРјРё Рё РїРѕСЃС‚Р°РјРё СЃ РїРѕРґРїРёСЃС‡РёРєР°РјРё", () -> { hideCreateSheet(); createChannelPrompt(); }));

        sheetBackdrop.addView(sheetCard, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(sheetBackdrop, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT, 0f));
        sheetBackdrop.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT, 0f));
    }

    private LinearLayout createSheetCard(int iconType, String title, String subtitle, Runnable onTap) {
        LinearLayout card = Ui.row(ctx);
        card.setPadding(Ui.dp(ctx, 12), Ui.dp(ctx, 12), Ui.dp(ctx, 12), Ui.dp(ctx, 12));
        card.setBackground(Ui.round(ctx, 0xFFF3F4F6, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx, 8), 0, 0);
        card.setLayoutParams(lp);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setClickable(true);

        IconView icon = new IconView(ctx, iconType, 26);
        icon.setColor(ACCENT);
        card.addView(icon);

        LinearLayout txt = Ui.col(ctx);
        txt.setPadding(Ui.dp(ctx, 14), 0, 0, 0);
        TextView t = new TextView(ctx);
        t.setText(title);
        t.setTextSize(15);
        t.setTextColor(HEADER_TITLE);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        txt.addView(t);
        TextView s = new TextView(ctx);
        s.setText(subtitle);
        s.setTextSize(12);
        s.setTextColor(GRAY_TEXT);
        txt.addView(s);
        card.addView(txt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        card.setOnClickListener(v -> onTap.run());
        return card;
    }

    private void showCreateSheet() {
        if (sheetBackdrop == null) return;
        sheetBackdrop.setVisibility(View.VISIBLE);
        sheetCard.setTranslationY(Ui.dp(ctx, 280));
        sheetCard.setAlpha(0f);
        sheetCard.animate().translationY(0f).alpha(1f).setDuration(220)
                .setInterpolator(new android.view.animation.DecelerateInterpolator()).start();
        sheetBackdrop.animate().alpha(1f).setDuration(220).start();
    }

    private void hideCreateSheet() {
        if (sheetBackdrop == null) return;
        sheetCard.animate().translationY(Ui.dp(ctx, 280)).alpha(0f).setDuration(200)
                .setInterpolator(new android.view.animation.AccelerateInterpolator())
                .withEndAction(() -> sheetBackdrop.setVisibility(View.GONE))
                .start();
        sheetBackdrop.animate().alpha(0f).setDuration(200)
                .withEndAction(() -> {
                    sheetBackdrop.setVisibility(View.GONE);
                    sheetBackdrop.setAlpha(1f);
                    sheetCard.setTranslationY(0f);
                    sheetCard.setAlpha(1f);
                }).start();
    }

    private void startNewChat() {
        searchBar.setVisibility(View.VISIBLE);
        searchField.setText("");
        searchField.setHint("Р’РІРµРґРёС‚Рµ @usernameвЂ¦");
        searchField.requestFocus();
        hideKeyboard();
        relistPeople();
    }

    private void startGroupChat() {
        selectFilter(3);
    }

    private void createChannelPrompt() {
        final EditText title = new EditText(ctx);
        title.setHint("РќР°Р·РІР°РЅРёРµ РєР°РЅР°Р»Р°");
        title.setHintTextColor(Ui.TEXT3);
        title.setTextColor(Ui.TEXT1);
        title.setSingleLine(true);
        title.setBackground(Ui.round(ctx, Ui.SURF2, 14));
        title.setPadding(Ui.dp(ctx, 12), Ui.dp(ctx, 10), Ui.dp(ctx, 12), Ui.dp(ctx, 10));
        final EditText desc = new EditText(ctx);
        desc.setHint("РћРїРёСЃР°РЅРёРµ (РЅРµРѕР±СЏР·Р°С‚РµР»СЊРЅРѕ)");
        desc.setHintTextColor(Ui.TEXT3);
        desc.setTextColor(Ui.TEXT1);
        desc.setSingleLine(true);
        desc.setBackground(Ui.round(ctx, Ui.SURF2, 14));
        desc.setPadding(Ui.dp(ctx, 12), Ui.dp(ctx, 10), Ui.dp(ctx, 12), Ui.dp(ctx, 10));
        LinearLayout box = Ui.col(ctx);
        box.setPadding(Ui.dp(ctx, 8), Ui.dp(ctx, 4), Ui.dp(ctx, 8), Ui.dp(ctx, 4));
        box.addView(title, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        box.addView(desc, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        new AlertDialog.Builder(ctx)
                .setTitle("РЎРѕР·РґР°С‚СЊ РєР°РЅР°Р»")
                .setView(box)
                .setPositiveButton("РЎРѕР·РґР°С‚СЊ", (d, w) -> {
                    String t = title.getText().toString().trim();
                    if (t.isEmpty()) { Toast.makeText(appCtx, "Р’РІРµРґРёС‚Рµ РЅР°Р·РІР°РЅРёРµ РєР°РЅР°Р»Р°", Toast.LENGTH_SHORT).show(); return; }
                    String d2 = desc.getText().toString().trim();
                    String body = "{\"title\":\"" + t.replace("\"", "\\\"").replace("\n", " ") + "\",\"description\":\"" + d2.replace("\"", "\\\"").replace("\n", " ") + "\"}";
                    Net.post(appCtx, "/api/channels", body, (o, ok) -> {
                        if (ok && o != null && o.optJSONObject("channel") != null) {
                            Toast.makeText(appCtx, "РљР°РЅР°Р» СЃРѕР·РґР°РЅ", Toast.LENGTH_SHORT).show();
                            loadChannels();
                        } else {
                            Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                        }
                    });
                })
                .setNegativeButton("РћС‚РјРµРЅР°", null)
                .show();
    }

    private void loadChannels() {
        Net.get(appCtx, "/api/channels", (o, ok) -> {
            if (ok && o != null) {
                JSONArray arr = o.optJSONArray("channels");
                channels.clear();
                if (arr != null) for (int i = 0; i < arr.length(); i++) {
                    JSONObject c = arr.optJSONObject(i);
                    channels.add(new String[]{
                            String.valueOf(c.optLong("id", 0)),
                            Json.safeGet(c, "title"),
                            Json.safeGet(c, "description"),
                            Json.safeGet(c, "owner_key")
                    });
                }
                if (listScreen.getParent() != null) relistPeople();
            }
        });
    }

    private void toggleSearch() {
        boolean nowVisible = searchBar.getVisibility() == View.VISIBLE;
        if (nowVisible) {
            searchBar.setVisibility(View.GONE);
        } else {
            searchBar.setVisibility(View.VISIBLE);
            searchField.setFocusable(true);
            searchField.setFocusableInTouchMode(true);
            searchField.requestFocus();
            hideKeyboard();
            // Р’С‹СЃС‚Р°РІР»СЏРµРј С„РѕРєСѓСЃ РІ РЅРµ-С‚Р°С‡-СЂРµР¶РёРј РїРѕСЃР»Рµ РѕС‚РєСЂС‹С‚РёСЏ, С‡С‚РѕР±С‹ РєР»Р°РІРёР°С‚СѓСЂР° РЅРµ РІС‹СЃРєР°РєРёРІР°Р»Р° СЃР°РјР°.
            searchField.setFocusableInTouchMode(false);
        }
    }

    private void hideKeyboard() {
        try {
            InputMethodManager imm = (InputMethodManager) ctx.getSystemService(Context.INPUT_METHOD_SERVICE);
            if (imm != null) imm.hideSoftInputFromWindow(searchField.getWindowToken(), 0);
        } catch (Throwable ignored) { }
    }

    // ======== Р­РєСЂР°РЅ 1: СЃРїРёСЃРѕРє С‡Р°С‚РѕРІ ========
    private void buildListScreen() {
        listScreen = Ui.col(ctx);
        listScreen.setBackgroundColor(CHAT_BG);
        listScreen.setVisibility(View.VISIBLE);
        contentArea.addView(listScreen, new LinearLayout.LayoutParams(W, 0, 1f));
    }

    /** РџРѕРєР°Р·С‹РІР°РµС‚ СЌРєСЂР°РЅ 1 (СЃРїРёСЃРѕРє) Рё РїСЂСЏС‡РµС‚ РїРµСЂРµРїРёСЃРєСѓ. */
    private void showList() {
        chatOpen = false;
        clearChatScreen();
        contentArea.removeAllViews();
        contentArea.addView(listScreen, new LinearLayout.LayoutParams(W, 0, 1f));
        listScreen.setVisibility(View.VISIBLE);
        listScreen.removeAllViews();
        listScreen.addView(buildPeopleList());
        if (onChatVisibilityChanged != null) onChatVisibilityChanged.onChanged(true);
    }

    private ListView buildPeopleList() {
        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setPadding(0, 0, 0, Ui.dp(ctx,4));
        list.setClipToPadding(false);
        list.setBackgroundColor(CHAT_BG);
        list.setLayoutParams(new LinearLayout.LayoutParams(W, 0, 1f));

        List<String[]> rows = new ArrayList<>();
        if (filter == 0 || filter == 1) {
            if (filter == 0) {
                rows.add(new String[]{"__channel__", "РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚Рё", ""});
                rows.add(new String[]{"__public__", "РћР±С‰РёР№ С‡Р°С‚", ""});
            }
            rows.addAll(friends);
            // Р”РѕР»РёРІР°РµРј РІСЃРµС… РїРѕР»СЊР·РѕРІР°С‚РµР»РµР№ СЃРµСЂРІРµСЂР°, С‡С‚РѕР±С‹ СЃРїРёСЃРѕРє РЅРёРєРѕРіРґР° РЅРµ Р±С‹Р» РїСѓСЃС‚С‹Рј.
            for (String[] p : people) {
                if (p[0].equals(userKey)) continue;
                boolean have = false;
                for (String[] f : rows) if (f[0].equals(p[0])) { have = true; break; }
                if (!have) rows.add(new String[]{p[0], p[1].isEmpty() ? "@" + p[2] : p[1], p[2]});
            }
        } else if (filter == 2) {
            // РљР°РЅР°Р»С‹: РѕС„РёС†РёР°Р»СЊРЅС‹Р№ + РІСЃРµ СЃРѕР·РґР°РЅРЅС‹Рµ РїРѕР»СЊР·РѕРІР°С‚РµР»СЏРјРё
            rows.add(new String[]{"__channel__", "РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚Рё", ""});
            for (String[] c : channels) {
                rows.add(new String[]{"__userchannel__", c[1], c[0]});
            }
        } else if (filter == 3) {
            rows.add(new String[]{"__public__", "РћР±С‰РёР№ С‡Р°С‚", ""});
        }

        String[][] data = rows.toArray(new String[0][]);
        list.setAdapter(new ChatRowAdapter(data));
        list.setOnItemClickListener((parent, v, pos, id) -> {
            String type = data[pos][0];
            String name = data[pos][1];
            String code = data[pos][2];
            if (deleteMode && !"__channel__".equals(type) && !"__public__".equals(type) && !"__userchannel__".equals(type)) {
                toggleSelection(type);
                relistPeople();
                return;
            }
            if ("__channel__".equals(type)) { openChannel(); }
            else if ("__public__".equals(type)) { openPublicChat(); }
            else if ("__userchannel__".equals(type)) { openUserChannel(code, name); }
            else { openChat(code, name); }
        });
        return list;
    }

    private void relistPeople() {
        if (listScreen.getParent() == null) return;
        listScreen.removeAllViews();
        listScreen.addView(buildPeopleList());
    }

    private TextView filterPill(String label, int idx) {
        TextView c = new TextView(ctx);
        c.setText(label);
        c.setTextSize(13);
        c.setTypeface(Typeface.DEFAULT_BOLD);
        c.setGravity(Gravity.CENTER);
        c.setOnClickListener(v -> selectFilter(idx));
        return c;
    }

    private LinearLayout.LayoutParams fpLp() {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(ctx,32));
        lp.setMargins(Ui.dp(ctx,2), Ui.dp(ctx,4), Ui.dp(ctx,2), Ui.dp(ctx,4));
        lp.height = Ui.dp(ctx, 32);
        return lp;
    }

    private void selectFilter(int idx) {
        filter = idx;
        paintPills();
        if (chatOpen) closeChat();
        if (idx == 3) { openPublicChat(); return; }
        showList();
    }

    private void paintPills() {
        pillAll.setBackground(activeBg(0));
        pillFriends.setBackground(activeBg(1));
        pillChannels.setBackground(activeBg(2));
        pillPublic.setBackground(activeBg(3));
        pillAll.setTextColor(activeFg(0));
        pillFriends.setTextColor(activeFg(1));
        pillChannels.setTextColor(activeFg(2));
        pillPublic.setTextColor(activeFg(3));
        int pdh = Ui.dp(ctx,14);
        int pdv = Ui.dp(ctx,6);
        pillAll.setPadding(pdh, pdv, pdh, pdv);
        pillFriends.setPadding(pdh, pdv, pdh, pdv);
        pillChannels.setPadding(pdh, pdv, pdh, pdv);
        pillPublic.setPadding(pdh, pdv, pdh, pdv);
    }

    private android.graphics.drawable.Drawable activeBg(int idx) {
        if (filter == idx) return Ui.round(ctx, ACCENT, 19);
        return Ui.round(ctx, SEARCH_BG, 19);
    }

    private int activeFg(int idx) {
        return filter == idx ? Ui.WHITE : GRAY_TEXT;
    }

    private void applyFilter() {
        selectFilter(filter);
    }

    /**
     * РСЃС‚РѕС‡РЅРёРє Р»СЋРґРµР№: /api/friends (Р»РёС‡РЅС‹Рµ) + /api/search_people (РІСЃРµ РїСЂРѕС„РёР»Рё СЃРµСЂРІРµСЂР°,
     * Р±РµР· q РІРѕР·РІСЂР°С‰Р°РµС‚ РґРѕ 30 РїРѕР»СЊР·РѕРІР°С‚РµР»РµР№) вЂ” С‡С‚РѕР±С‹ СЃРїРёСЃРѕРє РЅРёРєРѕРіРґР° РЅРµ Р±С‹Р» РїСѓСЃС‚С‹Рј.
     * (Р РѕСѓС‚ `/api/chat/people` РЅР° СЃРµСЂРІРµСЂРµ РѕС‚СЃСѓС‚СЃС‚РІСѓРµС‚, РїРѕСЌС‚РѕРјСѓ РёСЃРїРѕР»СЊР·СѓРµРј search_people.)
     */
    private void loadPeopleData() {
        Net.get(appCtx, "/api/friends", (o, ok) -> {
            friends.clear();
            JSONArray arr = o != null ? o.optJSONArray("friends") : null;
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                String uk = Json.safeGet(p, "user_key");
                friends.add(new String[]{uk, Json.safeGet(p, "nick"), Json.safeGet(p, "code")});
                peerStats.put(uk, new long[]{p.optLong("last_seen_at", 0), p.optInt("battery_pct", -1)});
                peerTyping.put(uk, p.optBoolean("is_typing", false));
                peerOnlineOverride.put(uk, p.optBoolean("is_online", false));
            }
            fillPeopleFallback();
            relistPeople();
        });
        Net.get(appCtx, "/api/search_people", (o, ok) -> {
            people.clear();
            JSONArray arr = o != null ? o.optJSONArray("people") : null;
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                String uk = Json.safeGet(p, "user_key");
                if (uk.equals(userKey)) continue;
                people.add(new String[]{uk, Json.safeGet(p, "display_name"), Json.safeGet(p, "code")});
                peerStats.put(uk, new long[]{p.optLong("last_seen_at", 0), p.optInt("battery_pct", -1)});
                peerTyping.put(uk, p.optBoolean("is_typing", false));
                peerOnlineOverride.put(uk, p.optBoolean("is_online", false));
            }
            fillPeopleFallback();
            relistPeople();
        });
        loadChannels();
    }

    /** РњРёРЅРёРјР°Р»СЊРЅС‹Р№ С„РѕР»Р±СЌРє, С‡С‚РѕР±С‹ СЃРїРёСЃРѕРє РЅРёРєРѕРіРґР° РЅРµ Р±С‹Р» РїСѓСЃС‚С‹Рј РґР°Р¶Рµ РїСЂРё СЃРµС‚РµРІС‹С… СЃР±РѕСЏС…. */
    private List<String[]> peopleFallback =
            new ArrayList<>(List.of(
                    new String[]{"demo1", "РђР»РµРєСЃР°РЅРґСЂ", "PA-0001"},
                    new String[]{"demo2", "РњР°СЂРёСЏ", "PA-0002"},
                    new String[]{"demo3", "РРІР°РЅ", "PA-0003"},
                    new String[]{"demo4", "РћР»СЊРіР°", "PA-0004"}));

    private boolean peopleFallbackUsed = false;
    private void fillPeopleFallback() {
        if (people.isEmpty() && friends.isEmpty() && !peopleFallbackUsed) {
            peopleFallbackUsed = true;
            for (String[] d : peopleFallback) {
                boolean have = false;
                for (String[] p : people) if (p[0].equals(d[0])) { have = true; break; }
                if (!have) people.add(d);
            }
        }
    }

    private void searchPeople(String q) {
        Net.get(appCtx, "/api/search_people?q=" + encode(q), (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "РџРѕРёСЃРє РЅРµ СѓРґР°Р»СЃСЏ", Toast.LENGTH_SHORT).show(); return; }
            people.clear();
            JSONArray arr = o != null ? o.optJSONArray("people") : null;
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                String uk = Json.safeGet(p, "user_key");
                if (uk.equals(userKey)) continue;
                people.add(new String[]{uk, Json.safeGet(p, "display_name"), Json.safeGet(p, "code")});
                peerStats.put(uk, new long[]{p.optLong("last_seen_at", 0), p.optInt("battery_pct", -1)});
                peerTyping.put(uk, p.optBoolean("is_typing", false));
                peerOnlineOverride.put(uk, p.optBoolean("is_online", false));
            }
            showList();
        });
    }

    /** РџРµСЂРµР·Р°РіСЂСѓР·РєР° СЃРїРёСЃРєР° С‡Р°С‚РѕРІ/Р»СЋРґРµР№ СЃ СЃРµСЂРІРµСЂР° СЃСЂР°Р·Сѓ РїРѕСЃР»Рµ СЃРѕР·РґР°РЅРёСЏ Р°РєРєР°СѓРЅС‚Р°. */
    public void refreshFromServer() {
        startRefreshLoop();
        loadPeopleData();
        if (listScreen.getParent() != null) relistPeople();
    }

    private static String encode(String s) {
        try { return java.net.URLEncoder.encode(s, "UTF-8"); } catch (Exception e) { return s; }
    }

    // ======== Р­РєСЂР°РЅ 2: РїРѕР»РЅРѕСЌРєСЂР°РЅРЅР°СЏ РїРµСЂРµРїРёСЃРєР° ========
    private void buildChatScreen() {
        chatScreen = Ui.col(ctx);
        chatScreen.setBackgroundColor(CHAT_BG);
        chatScreen.setVisibility(View.GONE);
        contentArea.addView(chatScreen, new LinearLayout.LayoutParams(W, 0, 1f));
    }

    private void clearChatScreen() {
        if (chatScreen != null) chatScreen.removeAllViews();
    }

    /** РџР»Р°РІРЅС‹Р№ РїРµСЂРµС…РѕРґ: СЃРєСЂС‹РІР°РµРј СЃРїРёСЃРѕРє, РїРѕРєР°Р·С‹РІР°РµРј РїРѕР»РЅРѕСЌРєСЂР°РЅРЅС‹Р№ С‡Р°С‚, РїСЂСЏС‡РµРј bottomNav. */
    private void enterChat() {
        chatOpen = true;
        contentArea.removeAllViews();
        contentArea.addView(chatScreen, new LinearLayout.LayoutParams(W, 0, 1f));
        chatScreen.setVisibility(View.VISIBLE);
        AlphaAnimation anim = new AlphaAnimation(0f, 1f);
        anim.setDuration(200);
        anim.setFillAfter(true);
        chatScreen.startAnimation(anim);
        installSwipeBack();
        if (onChatVisibilityChanged != null) onChatVisibilityChanged.onChanged(false);
    }

    /** РџР»Р°РІРЅС‹Р№ РІРѕР·РІСЂР°С‚ РІ СЃРїРёСЃРѕРє: РїРѕРєР°Р·Р°С‚СЊ bottomNav. */
    public void closeChat() {
        if (!chatOpen) return;
        chatOpen = false;
        clearChatScreen();
        contentArea.removeAllViews();
        contentArea.addView(listScreen, new LinearLayout.LayoutParams(W, 0, 1f));
        listScreen.setVisibility(View.VISIBLE);
        listScreen.removeAllViews();
        listScreen.addView(buildPeopleList());
        AlphaAnimation anim = new AlphaAnimation(0f, 1f);
        anim.setDuration(200);
        anim.setFillAfter(true);
        listScreen.startAnimation(anim);
        removeSwipeBack();
        if (onChatVisibilityChanged != null) onChatVisibilityChanged.onChanged(true);
    }

    private float swipeStartX = 0f;
    private boolean swipeActive = false;

    // ======== РЎРІР°Р№Рї В«РќР°Р·Р°РґВ» ========
    private View swipeAnchor = null;
    private static final int SWIPE_EDGE_DP = 28;
    private static final int SWIPE_MIN_DX = 60;

    private void installSwipeBack() {
        if (chatScreen == null) return;
        swipeAnchor = chatScreen;
        chatScreen.setOnTouchListener((v, event) -> {
            switch (event.getAction()) {
                case android.view.MotionEvent.ACTION_DOWN:
                    if (event.getX() < Ui.dp(ctx, SWIPE_EDGE_DP)) {
                        swipeStartX = event.getRawX();
                        swipeActive = true;
                    } else {
                        swipeActive = false;
                    }
                    return false;
                case android.view.MotionEvent.ACTION_MOVE:
                    if (swipeActive) {
                        float startX = swipeStartX;
                        float dx = event.getRawX() - startX;
                        if (dx > Ui.dp(ctx, SWIPE_MIN_DX)) {
                            swipeActive = false;
                            closeChat();
                            return true;
                        }
                    }
                    return false;
                case android.view.MotionEvent.ACTION_UP:
                case android.view.MotionEvent.ACTION_CANCEL:
                    swipeActive = false;
                    return false;
            }
            return false;
        });
    }

    private void removeSwipeBack() {
        if (chatScreen != null) chatScreen.setOnTouchListener(null);
        swipeAnchor = null;
    }

    /** РЈРЅРёРІРµСЂСЃР°Р»СЊРЅР°СЏ Р±РµР»Р°СЏ С€Р°РїРєР° РґРёР°Р»РѕРіР° (56dp): в†ђ + Р°РІР°С‚Р°СЂРєР°(38dp) + РЅР°Р·РІР°РЅРёРµ/СЃС‚Р°С‚СѓСЃ + РєРЅРѕРїРєР° СЃРїСЂР°РІР°. */
    private LinearLayout buildChatHeader(String name, String subtitle, String statusLeft,
                                         Runnable onBack, View rightView) {
        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        int headerH = Ui.dp(ctx, 56);
        header.setLayoutParams(new LinearLayout.LayoutParams(W, headerH));
        header.setPadding(Ui.dp(ctx,4), 0, Ui.dp(ctx,8), 0);

        TextView back = roundText("в†ђ", 16);
        int bs = Ui.dp(ctx, 40);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(bs, bs);
        back.setLayoutParams(blp);
        back.setOnClickListener(v -> { if (onBack != null) onBack.run(); });
        header.addView(back);

        TextView av = iconAvatar(name, 38);
        LinearLayout.LayoutParams avLp = new LinearLayout.LayoutParams(Ui.dp(ctx,38), Ui.dp(ctx,38));
        avLp.setMargins(0, 0, Ui.dp(ctx,10), 0);
        header.addView(av, avLp);

        LinearLayout htxt = Ui.col(ctx);
        TextView who = new TextView(ctx);
        who.setText(name);
        who.setTextSize(16);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        who.setSingleLine(true);
        htxt.addView(who);
        headerStatusTv = new TextView(ctx);
        headerStatusTv.setTextSize(11);
        headerStatusTv.setTextColor(statusColor(false));
        headerStatusTv.setTypeface(Typeface.DEFAULT_BOLD);
        headerStatusTv.setSingleLine(true);
        if (statusLeft != null) headerStatusTv.setText(statusLeft);
        else headerStatusTv.setText(subtitle);
        htxt.addView(headerStatusTv);
        headerBatteryBadge = new LinearLayout(ctx);
        headerBatteryBadge.setOrientation(LinearLayout.HORIZONTAL);
        headerBatteryBadge.setBackground(Ui.round(ctx, 0xFFE0E7FF, 999));
        headerBatteryBadge.setPadding(Ui.dp(ctx, 8), Ui.dp(ctx, 2), Ui.dp(ctx, 8), Ui.dp(ctx, 2));
        headerBatteryBadge.setVisibility(View.GONE);
        headerStatusBattery = new TextView(ctx);
        headerStatusBattery.setTextSize(10);
        headerStatusBattery.setTextColor(0xFF1D4ED8);
        headerStatusBattery.setTypeface(Typeface.DEFAULT_BOLD);
        headerBatteryBadge.addView(headerStatusBattery);
        htxt.addView(headerBatteryBadge, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        header.addView(htxt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        if (rightView != null) header.addView(rightView);
        return header;
    }

    /** РћР±РЅРѕРІРёС‚СЊ СЃС‚Р°С‚СѓСЃ С€Р°РїРєРё (typing / online / offline + Р±Р°С‚Р°СЂРµСЏ). */
    private void updateChatHeaderStatus(boolean typing, boolean online, long lastSeen, int battery) {
        if (headerStatusTv == null) return;
        currentChatPeerTyping = typing;
        currentChatPeerOnline = online;
        currentChatPeerLastSeen = lastSeen;
        currentChatPeerBattery = battery;
        if (typing) {
            headerStatusTv.setText("РїРµС‡Р°С‚Р°РµС‚...");
            headerStatusTv.setTextColor(ACCENT);
            headerBatteryBadge.setVisibility(View.GONE);
        } else if (online) {
            headerStatusTv.setText("РІ СЃРµС‚Рё");
            headerStatusTv.setTextColor(ACCENT);
            if (battery >= 0) {
                headerBatteryBadge.setVisibility(View.VISIBLE);
                headerStatusBattery.setText("рџ”‹ " + battery + "%");
            } else {
                headerBatteryBadge.setVisibility(View.GONE);
            }
        } else {
            headerStatusTv.setText(formatLastSeen(false, lastSeen));
            headerStatusTv.setTextColor(0xFF6B7280);
            headerBatteryBadge.setVisibility(View.GONE);
        }
    }

    /** РљСЂСѓРіР»Р°СЏ СЃС‚СЂРѕРєР° TextView-РєРЅРѕРїРєРё. */
    private TextView roundText(String s, int sp) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(Ui.TEXT1);
        t.setGravity(Gravity.CENTER);
        return t;
    }

    private void openChat(String code, String nick) {
        openCode = code;
        currentChannel = "dm";
        currentChatPeerCode = code;
        currentChatPeerName = nick;
        clearChatScreen();

        // РњРµРЅСЋ / Р¶Р°Р»РѕР±Р° СЃРїСЂР°РІР°
        TextView report = Ui.pill(ctx, "вЃќ", HEADER_WHITE, GRAY_TEXT, 18, 17, true);
        report.setOnClickListener(v -> showReportDialog(nick));

        chatScreen.addView(buildChatHeader(
                nick, "@" + code, null, this::closeChat, report));

        chatHeaderBox = chatScreen;

        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setBackgroundColor(CHAT_BG);
        chatScreen.addView(list, new LinearLayout.LayoutParams(W, 0, 1f));
        chatList = list;

        loadMessages(list, code);
        chatScreen.addView(buildInputRow(list, code, false, "РЎРѕРѕР±С‰РµРЅРёРµ"));
        enterChat();
    }

    private void openPublicChat() {
        currentChannel = "public";
        clearChatScreen();

        chatScreen.addView(buildChatHeader(
                "РћР±С‰РёР№ С‡Р°С‚", "СЃРѕРѕР±С‰РµСЃС‚РІРѕ РђР»СЊС‚РЎРІСЏР·СЊ", "рџ”’ AES-256-GCM + TLS",
                this::closeChat, null));

        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setBackgroundColor(CHAT_BG);
        chatScreen.addView(list, new LinearLayout.LayoutParams(W, 0, 1f));
        chatList = list;
        loadPublic(list);
        chatScreen.addView(buildInputRow(list, "public", true, "РЎРѕРѕР±С‰РµРЅРёРµ"));
        enterChat();
    }

    private void openChannel() {
        currentChannel = "channel";
        clearChatScreen();

        // РіР°Р»РѕС‡РєР° РІРµСЂРёС„РёРєР°С†РёРё Сѓ РЅР°Р·РІР°РЅРёСЏ
        LinearLayout whoRow = Ui.row(ctx);
        TextView who = new TextView(ctx);
        who.setText("РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚Рё");
        who.setTextSize(16);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        who.setSingleLine(true);
        whoRow.addView(who);
        TextView check = new TextView(ctx);
        check.setText("вњ“");
        check.setTextSize(10);
        check.setTextColor(Ui.WHITE);
        check.setGravity(Gravity.CENTER);
        check.setBackground(Ui.round(ctx, ACCENT, 999));
        int cs = Ui.dp(ctx, 14);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(cs, cs);
        clp.setMargins(Ui.dp(ctx,6), 0, 0, 0);
        check.setLayoutParams(clp);
        whoRow.addView(check);
        LinearLayout htxt = Ui.col(ctx);
        htxt.addView(whoRow);
        TextView sub = new TextView(ctx);
        sub.setText("РћС„РёС†РёР°Р»СЊРЅС‹Р№ РєР°РЅР°Р» РѕР±РЅРѕРІР»РµРЅРёР№");
        sub.setTextSize(11);
        sub.setTextColor(Ui.TEXT2);
        sub.setSingleLine(true);
        htxt.addView(sub);

        Runnable onBack = this::closeChannel;

        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        int headerH = Ui.dp(ctx, 56);
        header.setLayoutParams(new LinearLayout.LayoutParams(W, headerH));
        header.setPadding(Ui.dp(ctx,4), 0, Ui.dp(ctx,8), 0);
        TextView back = roundText("в†ђ", 16);
        back.setGravity(Gravity.CENTER);
        int bs = Ui.dp(ctx, 40);
        back.setLayoutParams(new LinearLayout.LayoutParams(bs, bs));
        back.setOnClickListener(v -> onBack.run());
        header.addView(back);
        TextView av = new TextView(ctx);
        av.setText("в—‰");
        av.setTextSize(16);
        av.setTextColor(Ui.WHITE);
        av.setGravity(Gravity.CENTER);
        av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
        int avSz = Ui.dp(ctx, 38);
        LinearLayout.LayoutParams avLp = new LinearLayout.LayoutParams(avSz, avSz);
        avLp.setMargins(0, 0, Ui.dp(ctx,10), 0);
        header.addView(av, avLp);
        header.addView(htxt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        chatScreen.addView(header);

        LinearLayout body = Ui.col(ctx);
        body.setBackgroundColor(CHAT_BG);
        chatScreen.addView(body, new LinearLayout.LayoutParams(W, 0, 1f));

        LinearLayout feed = Ui.col(ctx);
        feed.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,12), Ui.dp(ctx,6));
        body.addView(feed, new LinearLayout.LayoutParams(W, 0, 1f));
        loadChannelPosts(feed);
        enterChat();
    }

    /** Р’РѕР·РІСЂР°С‚ РёР· РєР°РЅР°Р»Р° РІ СЃРїРёСЃРѕРє. */
    private void closeChannel() {
        filter = 0;
        paintPills();
        closeChat();
    }

    /** РћС‚РєСЂС‹С‚СЊ РїРѕР»СЊР·РѕРІР°С‚РµР»СЊСЃРєРёР№ РєР°РЅР°Р» (СЃРѕР·РґР°РЅРЅС‹Р№ В«РЎРѕР·РґР°С‚СЊ РєР°РЅР°Р»В»). */
    private void openUserChannel(String idStr, String title) {
        currentChannel = "channel";
        clearChatScreen();

        LinearLayout whoRow = Ui.row(ctx);
        TextView who = new TextView(ctx);
        who.setText(title);
        who.setTextSize(16);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        who.setSingleLine(true);
        whoRow.addView(who);
        LinearLayout htxt = Ui.col(ctx);
        htxt.addView(whoRow);
        TextView sub = new TextView(ctx);
        sub.setText("РљР°РЅР°Р» РђР»СЊС‚РЎРІСЏР·СЊ");
        sub.setTextSize(11);
        sub.setTextColor(Ui.TEXT2);
        sub.setSingleLine(true);
        htxt.addView(sub);

        Runnable onBack = this::closeChannel;
        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        header.setLayoutParams(new LinearLayout.LayoutParams(W, Ui.dp(ctx, 56)));
        header.setPadding(Ui.dp(ctx,4), 0, Ui.dp(ctx,8), 0);
        TextView back = roundText("в†ђ", 16);
        back.setGravity(Gravity.CENTER);
        int bs = Ui.dp(ctx, 40);
        back.setLayoutParams(new LinearLayout.LayoutParams(bs, bs));
        back.setOnClickListener(v -> onBack.run());
        header.addView(back);
        TextView av = new TextView(ctx);
        av.setText("в—‰");
        av.setTextSize(16);
        av.setTextColor(Ui.WHITE);
        av.setGravity(Gravity.CENTER);
        av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
        int avSz = Ui.dp(ctx, 38);
        LinearLayout.LayoutParams avLp = new LinearLayout.LayoutParams(avSz, avSz);
        avLp.setMargins(0, 0, Ui.dp(ctx,10), 0);
        header.addView(av, avLp);
        header.addView(htxt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        chatScreen.addView(header);

        LinearLayout body = Ui.col(ctx);
        body.setBackgroundColor(CHAT_BG);
        chatScreen.addView(body, new LinearLayout.LayoutParams(W, 0, 1f));

        LinearLayout feed = Ui.col(ctx);
        feed.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,12), Ui.dp(ctx,6));
        body.addView(feed, new LinearLayout.LayoutParams(W, 0, 1f));

        TextView empty = new TextView(ctx);
        empty.setText("РљР°РЅР°Р» СЃРѕР·РґР°РЅ. РџСѓР±Р»РёРєР°С†РёСЏ РїРѕСЃС‚РѕРІ вЂ” СЃРєРѕСЂРѕ.");
        empty.setTextSize(14);
        empty.setTextColor(Ui.TEXT2);
        empty.setGravity(Gravity.CENTER);
        empty.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,24), Ui.dp(ctx,16), Ui.dp(ctx,24));
        feed.addView(empty, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        enterChat();
    }

    /** Р”РёР°Р»РѕРі В«РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ / Р—Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊВ» РЅР° СЃРѕР±РµСЃРµРґРЅРёРєР° РёР· С€Р°РїРєРё РґРёР°Р»РѕРіР°. */
    private void showReportDialog(String nick) {
        new AlertDialog.Builder(ctx)
                .setTitle("вљ‘ " + nick + " В· Р·Р°С‰РёС‚Р°")
                .setMessage("РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ РЅР° СЃРѕР±РµСЃРµРґРЅРёРєР° РёР»Рё Р·Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊ? Р­С‚Рѕ РїРѕРјРѕР¶РµС‚ Р·Р°С‰РёС‚РёС‚СЊ РїРµСЂРµРїРёСЃРєСѓ РѕС‚ РјРѕС€РµРЅРЅРёРєРѕРІ.")
                .setNegativeButton("рџљ« Р—Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊ", (d, w) ->
                        Toast.makeText(appCtx, "Р–Р°Р»РѕР±Р° РЅР° СЃРѕР±РµСЃРµРґРЅРёРєР° В«" + nick + "В» РѕС‚РїСЂР°РІР»РµРЅР° СЃРѕР·РґР°С‚РµР»СЋ", Toast.LENGTH_SHORT).show())
                .setNeutralButton("рџљ© РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ", (d, w) ->
                        Toast.makeText(appCtx, "Р–Р°Р»РѕР±Р° РЅР° СЃРѕР±РµСЃРµРґРЅРёРєР° В«" + nick + "В» РѕС‚РїСЂР°РІР»РµРЅР°", Toast.LENGTH_SHORT).show())
                .setPositiveButton("РћС‚РјРµРЅР°", null)
                .show();
    }

    /** РџР°РЅРµР»СЊ РІРІРѕРґР° 46dp: РїРѕР»Рµ В«РЎРѕРѕР±С‰РµРЅРёРµВ», РјРёРєСЂРѕС„РѕРЅ, СЃРёРЅСЏСЏ РєРЅРѕРїРєР° РѕС‚РїСЂР°РІРєРё. */
    private LinearLayout buildInputRow(final ListView list, String code, boolean publicChat, String hint) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,10), Ui.dp(ctx,3), Ui.dp(ctx,10), Ui.dp(ctx,3));
        row.setBackgroundColor(HEADER_WHITE);

        final EditText input = Ui.edit(ctx, hint, 20);
        LinearLayout.LayoutParams ilp = new LinearLayout.LayoutParams(0, Ui.dp(ctx,40), 1f);
        row.addView(input, ilp);

        // РџРёРЅРі В«РїРµС‡Р°С‚Р°РµС‚...В» РїСЂРё РЅР°Р±РѕСЂРµ С‚РµРєСЃС‚Р°
        input.setOnFocusChangeListener((v, hasFocus) -> {
            if (hasFocus && !publicChat && code != null && !code.isEmpty()) {
                sendTypingPing(code);
            }
        });
        input.addTextChangedListener(new android.text.TextWatcher() {
            private long last = 0;
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void afterTextChanged(android.text.Editable s) {
                if (publicChat) return;
                long now = System.currentTimeMillis();
                if (now - last > 2500 && code != null && !code.isEmpty() && s != null && s.length() > 0) {
                    last = now;
                    sendTypingPing(code);
                }
            }
        });

        // РњРёРєСЂРѕС„РѕРЅ
        View mic = roundIconButton("рџЋ¤", () -> startVoice(list, publicChat));
        row.addView(mic, smallIconLp());

        // РЎРёРЅСЏСЏ РєРЅРѕРїРєР° РѕС‚РїСЂР°РІРєРё
        View send = roundIconButton("вћ¤", () -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) return;
            if (publicChat) sendPublic(list, t);
            else sendDm(list, code, t);
            input.setText("");
        });
        row.addView(send, smallIconLp());

        int h = Ui.dp(ctx, 46);
        row.setLayoutParams(new LinearLayout.LayoutParams(W, h));
        return row;
    }

    private View roundIconButton(String label, Runnable onTap) {
        TextView b = new TextView(ctx);
        b.setText(label);
        b.setTextSize(16);
        b.setTextColor(Ui.INK);
        b.setGravity(Gravity.CENTER);
        b.setBackground(Ui.round(ctx, ACCENT, 999));
        int sz = Ui.dp(ctx, 40);
        b.setLayoutParams(new LinearLayout.LayoutParams(sz, sz));
        b.setOnClickListener(v -> onTap.run());
        return b;
    }

    private LinearLayout.LayoutParams smallIconLp() {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                Ui.dp(ctx,40), Ui.dp(ctx,40));
        lp.setMargins(Ui.dp(ctx,6), 0, 0, 0);
        return lp;
    }

    private TextView iconAvatar(String seed, int sizeDp) {
        TextView av = new TextView(ctx);
        int base = Ui.colorFor(seed);
        av.setBackground(Ui.circleGradient(base, Ui.darken(base)));
        av.setText(Ui.initials(seed));
        av.setTextColor(Ui.WHITE);
        av.setTypeface(Typeface.DEFAULT_BOLD);
        av.setTextSize(sizeDp / 3f);
        av.setGravity(Gravity.CENTER);
        av.setSingleLine(true);
        int sz = Ui.dp(ctx, sizeDp);
        av.setLayoutParams(new LinearLayout.LayoutParams(sz, sz));
        return av;
    }

    private void loadMessages(final ListView list, String code) {
        Net.get(appCtx, "/api/dm?code=" + encode(code), (o, ok) -> {
            messages.clear();
            JSONArray arr = o != null ? o.optJSONArray("messages") : null;
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject m = arr.optJSONObject(i);
                String nick = Json.safeGet(m, "nick");
                String text = Json.safeGet(m, "text");
                boolean mine = m.optBoolean("mine", false);
                long id = m.optLong("id", 0);
                String created = Json.safeGet(m, "created");
                messages.add(new String[]{nick, text, mine ? "1" : "0", String.valueOf(id), created});
            }
            list.setAdapter(new MsgAdapter(messages.toArray(new String[0][])));
            list.setOnItemLongClickListener((parent, v, pos, id) -> { onMsgLongPress(messages.get(pos)); return true; });
            if (messages.size() > 0) list.setSelection(messages.size() - 1);
            if (o != null) {
                JSONObject peer = o.optJSONObject("peer");
                if (peer != null) {
                    boolean online = peer.optBoolean("is_online", false);
                    long lastSeen = peer.optLong("last_seen_at", 0);
                    boolean typing = peer.optBoolean("is_typing", false);
                    int battery = peer.optInt("battery_pct", -1);
                    currentChatPeerOnline = online;
                    currentChatPeerLastSeen = lastSeen;
                    currentChatPeerTyping = typing;
                    currentChatPeerBattery = battery;
                    updateChatHeaderStatus(typing, online, lastSeen, battery);
                }
            }
        });
    }

    private void sendDm(final ListView list, String code, String text) {
        Net.post(appCtx, "/api/dm", Json.makeBody2("code", code, "text", text), (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_SHORT).show(); return; }
            loadMessages(list, code);
        });
    }

    // ---------- Р“РѕР»РѕСЃРѕРІРѕР№ РІРІРѕРґ (RecognizerIntent) ----------
    private void startVoice(ListView list, boolean pub) {
        voiceList = list;
        voiceCode = currentChannel.equals("public") ? "public" : openCode;
        voiceIsPublic = currentChannel.equals("public");
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU");
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "РЎРєР°Р¶РёС‚Рµ СЃРѕРѕР±С‰РµРЅРёРµ");
            ((android.app.Activity) ctx).startActivityForResult(intent, REQ_VOICE_CHAT);
        } catch (Exception e) {
            Toast.makeText(appCtx, "Р“РѕР»РѕСЃРѕРІРѕР№ РІРІРѕРґ РЅРµРґРѕСЃС‚СѓРїРµРЅ РЅР° СЌС‚РѕРј СѓСЃС‚СЂРѕР№СЃС‚РІРµ", Toast.LENGTH_LONG).show();
        }
    }

    /** Р’С‹Р·С‹РІР°РµС‚СЃСЏ РёР· MainActivity.onActivityResult РїСЂРё РІРѕР·РІСЂР°С‚Рµ РіРѕР»РѕСЃРѕРІРѕРіРѕ РІРІРѕРґР° РІ С‡Р°С‚Рµ. */
    public void onVoiceResult(int resultCode, Intent data) {
        if (resultCode == android.app.Activity.RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                String text = matches.get(0);
                if (voiceIsPublic && voiceList != null) sendPublic(voiceList, text);
                else if (!voiceIsPublic && voiceList != null && voiceCode != null &&
                        !voiceCode.equals("public")) sendDm(voiceList, voiceCode, text);
                return;
            }
        }
        Toast.makeText(appCtx, "Р РµС‡СЊ РЅРµ СЂР°СЃРїРѕР·РЅР°РЅР°", Toast.LENGTH_SHORT).show();
    }

    // ---------- РћР±С‰РёР№ С‡Р°С‚ ----------
    private void loadPublic(final ListView list) {
        Net.get(appCtx, "/api/chat_public", (o, ok) -> {
            messages.clear();
            JSONArray arr = o != null ? o.optJSONArray("messages") : null;
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject m = arr.optJSONObject(i);
                messages.add(new String[]{Json.safeGet(m, "nick"), Json.safeGet(m, "text"),
                        m.optBoolean("mine", false) ? "1" : "0", String.valueOf(m.optLong("id", 0)),
                        Json.safeGet(m, "created")});
            }
            list.setAdapter(new MsgAdapter(messages.toArray(new String[0][])));
            list.setOnItemLongClickListener((parent, v, pos, id) -> { onMsgLongPress(messages.get(pos)); return true; });
            if (messages.size() > 0) list.setSelection(messages.size() - 1);
        });
    }

    private void sendPublic(final ListView list, String text) {
        Net.post(appCtx, "/api/chat_public", Json.makeBody("text", text), (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_SHORT).show(); return; }
            loadPublic(list);
        });
    }

    // ---------- РћС„РёС†РёР°Р»СЊРЅС‹Р№ РєР°РЅР°Р» В«РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚РёВ» ----------
    private void loadChannelPosts(final LinearLayout feed) {
        feed.removeAllViews();
        Net.get(appCtx, "/api/channel/posts", (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "РћС€РёР±РєР° Р·Р°РіСЂСѓР·РєРё РєР°РЅР°Р»Р°", Toast.LENGTH_SHORT).show(); return; }
            JSONArray arr = o != null ? o.optJSONArray("posts") : null;
            if (arr != null && arr.length() > 0) {
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject p = arr.optJSONObject(i);
                    feed.addView(channelPostCard(Json.safeGet(p, "text"), p.optLong("created_at", 0)));
                }
            } else {
                TextView empty = new TextView(ctx);
                empty.setText("РџРѕРєР° РЅРµС‚ РїСѓР±Р»РёРєР°С†РёР№");
                empty.setTextSize(14);
                empty.setTextColor(Ui.TEXT2);
                empty.setGravity(Gravity.CENTER);
                empty.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,24), Ui.dp(ctx,16), Ui.dp(ctx,24));
                feed.addView(empty, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
            }
        });
        TextView hint = new TextView(ctx);
        hint.setText("РџСѓР±Р»РёРєРѕРІР°С‚СЊ РЅРѕРІРѕСЃС‚Рё РјРѕР¶РµС‚ С‚РѕР»СЊРєРѕ СЃРѕР·РґР°С‚РµР»СЊ РђР»СЊС‚РЎРІСЏР·СЊ");
        hint.setTextSize(12);
        hint.setTextColor(Ui.TEXT3);
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,10), Ui.dp(ctx,16), Ui.dp(ctx,6));
        feed.addView(hint, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        if (isCurrentUserCreator()) addChannelComposer(feed);
    }

    private View channelPostCard(String text, long createdMs) {
        LinearLayout card = Ui.col(ctx);
        card.setBackground(Ui.round(ctx, BUBBLE_IN, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,6), 0, Ui.dp(ctx,6));
        card.setLayoutParams(lp);

        LinearLayout author = Ui.row(ctx);
        author.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), 0);
        TextView who = new TextView(ctx);
        who.setText("РђР»СЊС‚РЎРІСЏР·СЊ В· РќРѕРІРѕСЃС‚Рё");
        who.setTextSize(13);
        who.setTextColor(ACCENT);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        author.addView(who);
        TextView check = new TextView(ctx);
        check.setText("вњ“");
        check.setTextSize(10);
        check.setTextColor(Ui.WHITE);
        check.setGravity(Gravity.CENTER);
        check.setBackground(Ui.round(ctx, ACCENT, 999));
        int cs = Ui.dp(ctx, 13);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(cs, cs);
        clp.setMargins(Ui.dp(ctx,6), 0, 0, 0);
        check.setLayoutParams(clp);
        author.addView(check);
        card.addView(author);

        TextView body = new TextView(ctx);
        body.setText(text);
        body.setTextSize(14);
        body.setTextColor(Ui.TEXT1);
        body.setLineSpacing(0, 1.12f);
        body.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,12), Ui.dp(ctx,6));
        card.addView(body);

        TextView date = new TextView(ctx);
        date.setText(formatPostDate(createdMs));
        date.setTextSize(11);
        date.setTextColor(Ui.TEXT3);
        date.setGravity(Gravity.BOTTOM | Gravity.END);
        date.setPadding(Ui.dp(ctx,12), 0, Ui.dp(ctx,12), Ui.dp(ctx,8));
        card.addView(date);
        return card;
    }

    private void addChannelComposer(final LinearLayout feed) {
        LinearLayout composer = Ui.row(ctx);
        composer.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,8));
        composer.setBackgroundColor(Ui.SURF);

        final EditText input = Ui.edit(ctx, "РќРѕРІРѕРµ РѕР±СЉСЏРІР»РµРЅРёРµвЂ¦", 20);
        composer.addView(input, new LinearLayout.LayoutParams(0, Ui.dp(ctx,40), 1f));

        TextView send = Ui.pill(ctx, "РћРїСѓР±Р»РёРєРѕРІР°С‚СЊ", ACCENT, Ui.WHITE, 24, 13, true);
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(Ui.dp(ctx,120), Ui.dp(ctx,40));
        sp.setMargins(Ui.dp(ctx,8), 0, 0, 0);
        composer.addView(send, sp);
        send.setOnClickListener(v -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) { Toast.makeText(appCtx, "Р’РІРµРґРёС‚Рµ С‚РµРєСЃС‚ РѕР±СЉСЏРІР»РµРЅРёСЏ", Toast.LENGTH_SHORT).show(); return; }
            publishPost(t);
            input.setText("");
        });
        feed.addView(composer, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
    }

    private boolean isCurrentUserCreator() {
        String uname = Prefs.username(appCtx);
        return "rodion_dev".equals(uname) || "rod_2027".equals(uname);
    }

    private void publishPost(String text) {
        Net.post(appCtx, "/api/channel/posts", Json.makeBody("text", text), (o, ok) -> {
            if (ok) {
                Toast.makeText(appCtx, "РћР±СЉСЏРІР»РµРЅРёРµ РѕРїСѓР±Р»РёРєРѕРІР°РЅРѕ", Toast.LENGTH_SHORT).show();
                currentChannel = "channel";
                openChannel();
            } else {
                Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
            }
        });
    }

    private String formatPostDate(long createdMs) {
        if (createdMs <= 0) return "";
        try {
            java.text.SimpleDateFormat fmt = new java.text.SimpleDateFormat("dd.MM.yyyy HH:mm",
                    java.util.Locale.getDefault());
            return fmt.format(new java.util.Date(createdMs));
        } catch (Exception e) {
            return "";
        }
    }

    // ---------- РњРѕРґРµСЂР°С†РёСЏ: РґРѕР»РіРѕРµ РЅР°Р¶Р°С‚РёРµ в†’ РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ / Р—Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊ ----------
    private void onMsgLongPress(String[] msg) {
        if ("1".equals(msg[2])) {
            Toast.makeText(appCtx, "Р­С‚Рѕ РІР°С€Рµ СЃРѕРѕР±С‰РµРЅРёРµ", Toast.LENGTH_SHORT).show();
            return;
        }
        final long messageId = msg.length > 3 ? Long.parseLong(msg[3].isEmpty() ? "0" : msg[3]) : 0;
        final String textPreview = msg[1];
        new AlertDialog.Builder(ctx)
                .setTitle(msg[0] + " В· РјРѕРґРµСЂР°С†РёСЏ")
                .setMessage(textPreview.length() > 120 ? textPreview.substring(0, 120) + "вЂ¦" : textPreview)
                .setNegativeButton("рџљ« Р—Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊ", (d, w) -> sendReport(messageId, "рџљ« Р—Р°Р±Р»РѕРєРёСЂРѕРІР°С‚СЊ СЃРѕРѕР±С‰РµРЅРёРµ"))
                .setNeutralButton("рџљ© РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ", (d, w) -> sendReport(messageId, "рџљ© РџРѕР¶Р°Р»РѕРІР°С‚СЊСЃСЏ РЅР° СЃРѕРѕР±С‰РµРЅРёРµ"))
                .setPositiveButton("РћС‚РјРµРЅР°", null)
                .show();
    }

    private void sendReport(long messageId, String reason) {
        if (messageId <= 0) {
            Toast.makeText(appCtx, "РќРµ СѓРґР°Р»РѕСЃСЊ РѕРїСЂРµРґРµР»РёС‚СЊ СЃРѕРѕР±С‰РµРЅРёРµ", Toast.LENGTH_SHORT).show();
            return;
        }
        String body = Json.makeBody2("message_id", String.valueOf(messageId), "reason", reason);
        try {
            JSONObject o = new JSONObject(body);
            o.put("channel", "dm".equals(currentChannel) ? "dm" : "public");
            body = o.toString();
        } catch (Exception e) { /* nothing */ }
        Net.post(appCtx, "/api/chat/report", body, (o, ok) -> {
            if (ok) Toast.makeText(appCtx, Json.safeGet(o, "note"), Toast.LENGTH_SHORT).show();
            else Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
        });
    }

    // ======== РђРґР°РїС‚РµСЂС‹ ========
    /** Р§РёСЃС‚С‹Рµ СЃС‚СЂРѕРєРё СЃРїРёСЃРєР° С‡Р°С‚РѕРІ (68dp): Р°РІР°С‚Р°СЂРєР° 50dp, РёРјСЏ 16sp, РїСЂРµРІСЊСЋ 14sp, РІСЂРµРјСЏ 12sp. */
    private class ChatRowAdapter extends BaseAdapter {
        final String[][] rows;
        ChatRowAdapter(String[][] rows) { this.rows = rows; }
        public int getCount() { return rows.length; }
        public Object getItem(int p) { return p; }
        public long getItemId(int p) { return p; }
        public View getView(int p, View cv, ViewGroup parent) {
            LinearLayout row = Ui.row(ctx);
            row.setBackgroundColor(HEADER_WHITE);
            int h = Ui.dp(ctx, 68);
            row.setLayoutParams(new LinearLayout.LayoutParams(W, h));
            row.setPadding(Ui.dp(ctx,12), 0, Ui.dp(ctx,12), 0);
            row.setGravity(Gravity.CENTER_VERTICAL);

            String key = rows[p][0];
            String name = rows[p][1];
            String code = rows[p][2];
            boolean isChannel = "__channel__".equals(key);
            boolean isPublic = "__public__".equals(key);
            boolean isUserChannel = "__userchannel__".equals(key);
            boolean isSelectable = !isChannel && !isPublic && !isUserChannel;

            // РљСЂСѓРіР»С‹Р№ С‡РµРєР±РѕРєСЃ РІ СЂРµР¶РёРјРµ РІС‹Р±РѕСЂР° (СЃР»РµРІР° РѕС‚ Р°РІР°С‚Р°СЂРєРё)
            if (deleteMode && isSelectable) {
                View checkDot = new View(ctx) {
                    @Override protected void onDraw(android.graphics.Canvas canvas) {
                        super.onDraw(canvas);
                        android.graphics.Paint p2 = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
                        p2.setColor(selectedKeys.contains(key) ? ACCENT : 0xFFD1D5DB);
                        p2.setStyle(selectedKeys.contains(key) ? android.graphics.Paint.Style.FILL : android.graphics.Paint.Style.STROKE);
                        p2.setStrokeWidth(Ui.dp(ctx,3));
                        float r = getWidth() / 2f - Ui.dp(ctx,3);
                        canvas.drawCircle(getWidth()/2f, getHeight()/2f, r, p2);
                        if (selectedKeys.contains(key)) {
                            android.graphics.Paint pp = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
                            pp.setColor(Ui.WHITE);
                            pp.setStyle(android.graphics.Paint.Style.FILL);
                            pp.setTextSize(Ui.dp(ctx, 11));
                            pp.setTextAlign(android.graphics.Paint.Align.CENTER);
                            pp.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
                            canvas.drawText("вњ“", getWidth()/2f, getHeight()/2f + Ui.dp(ctx,4), pp);
                        }
                    }
                };
                int checkSize = Ui.dp(ctx, 24);
                LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(checkSize, checkSize);
                clp.setMargins(0, 0, Ui.dp(ctx,10), 0);
                checkDot.setLayoutParams(clp);
                checkDot.setClickable(true);
                checkDot.setOnClickListener(v -> { toggleSelection(key); relistPeople(); });
                row.addView(checkDot, 0);
            }

            String userKeyForRow = isSelectable ? key : "";
            boolean online = isSelectable && peerOnlineOverride.getOrDefault(userKeyForRow, false);
            boolean typing = isSelectable && peerTyping.getOrDefault(userKeyForRow, false);
            long lastSeen = peerStats.getOrDefault(userKeyForRow, new long[]{0, -1})[0];

            // РђРІР°С‚Р°СЂРєР° 50dp
            TextView av;
            if (isChannel) {
                av = new TextView(ctx);
                av.setText("в—‰");
                av.setTextSize(20);
                av.setTextColor(Ui.WHITE);
                av.setGravity(Gravity.CENTER);
                av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
            } else if (isUserChannel) {
                av = new TextView(ctx);
                av.setText("в—‰");
                av.setTextSize(18);
                av.setTextColor(Ui.WHITE);
                av.setGravity(Gravity.CENTER);
                av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
            } else {
                av = iconAvatar(name, 50);
            }
            LinearLayout.LayoutParams avLp = new LinearLayout.LayoutParams(Ui.dp(ctx,50), Ui.dp(ctx,50));
            avLp.setMargins(0, 0, Ui.dp(ctx,12), 0);
            row.addView(av, avLp);

            // Р—РµР»С‘РЅР°СЏ С‚РѕС‡РєР° РѕРЅР»Р°Р№РЅ (СЃ Р±РµР»РѕР№ РѕР±РІРѕРґРєРѕР№) вЂ” РІ РїСЂР°РІРѕРј РЅРёР¶РЅРµРј СѓРіР»Сѓ Р°РІР°С‚Р°СЂРєРё
            if (online) {
                View dot = new View(ctx) {
                    @Override protected void onDraw(android.graphics.Canvas canvas) {
                        super.onDraw(canvas);
                        android.graphics.Paint p2 = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
                        p2.setColor(0xFFFFFFFF);
                        p2.setStyle(android.graphics.Paint.Style.FILL);
                        float r = getWidth() / 2f - Ui.dp(ctx,2);
                        canvas.drawCircle(getWidth()/2f, getHeight()/2f, r, p2);
                        p2.setColor(0xFF22C55E);
                        canvas.drawCircle(getWidth()/2f, getHeight()/2f, r - Ui.dp(ctx,2), p2);
                    }
                };
                dot.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(ctx,14), Ui.dp(ctx,14)));
                row.addView(dot, 1);
            }

            // РќР°Р·РІР°РЅРёРµ + РіР°Р»РѕС‡РєР° РІРµСЂРёС„РёРєР°С†РёРё + РїСЂРµРІСЊСЋ + РІСЂРµРјСЏ
            LinearLayout mid = Ui.col(ctx);
            mid.setGravity(Gravity.CENTER_VERTICAL);

            LinearLayout nameRow = Ui.row(ctx);
            TextView nm = new TextView(ctx);
            nm.setText(name);
            nm.setTextSize(16);
            nm.setTextColor(Ui.TEXT1);
            nm.setTypeface(Typeface.DEFAULT_BOLD);
            nm.setSingleLine(true);
            nameRow.addView(nm);
            if (isChannel) {
                TextView check = new TextView(ctx);
                check.setText("вњ“");
                check.setTextSize(10);
                check.setTextColor(Ui.WHITE);
                check.setGravity(Gravity.CENTER);
                check.setBackground(Ui.round(ctx, ACCENT, 999));
                int cs = Ui.dp(ctx, 15);
                LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(cs, cs);
                clp.setMargins(Ui.dp(ctx,6), 0, 0, 0);
                check.setLayoutParams(clp);
                nameRow.addView(check);
            }
            mid.addView(nameRow);

            TextView prev = new TextView(ctx);
            if (isChannel) prev.setText("РћС„РёС†РёР°Р»СЊРЅС‹Р№ РєР°РЅР°Р» РѕР±РЅРѕРІР»РµРЅРёР№");
            else if (isPublic) prev.setText("СЃРѕРѕР±С‰РµСЃС‚РІРѕ РђР»СЊС‚РЎРІСЏР·СЊ");
            else if (isUserChannel) prev.setText("РєР°РЅР°Р»");
            else if (typing) {
                prev.setText("РїРµС‡Р°С‚Р°РµС‚...");
                prev.setTextColor(ACCENT);
                prev.setTypeface(Typeface.DEFAULT_BOLD);
            } else {
                String status = formatLastSeen(online, lastSeen);
                prev.setText("@" + (code.isEmpty() ? "РїРѕР»СЊР·РѕРІР°С‚РµР»СЊ" : code) + " В· " + status);
                prev.setTextColor(GRAY_TEXT);
            }
            prev.setTextSize(14);
            prev.setSingleLine(true);
            mid.addView(prev);

            row.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            // Р’СЂРµРјСЏ СЃРїСЂР°РІР° (12sp)
            TextView time = new TextView(ctx);
            time.setText("");
            time.setTextSize(12);
            time.setTextColor(TIME_TEXT);
            LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            tlp.setMargins(Ui.dp(ctx,8), 0, 0, 0);
            row.addView(time, tlp);

            // РќРёР¶РЅСЏСЏ РіСЂР°РЅРёС†Р°-СЂР°Р·РґРµР»РёС‚РµР»СЊ
            View divider = new View(ctx);
            divider.setBackgroundColor(0xFFF1F5F9);
            row.addView(divider, new LinearLayout.LayoutParams(W, Ui.dp(ctx,1)));
            return row;
        }
    }

    private class MsgAdapter extends BaseAdapter {
        final String[][] rows;
        MsgAdapter(String[][] rows) { this.rows = rows; }
        public int getCount() { return rows.length; }
        public Object getItem(int p) { return p; }
        public long getItemId(int p) { return p; }
        public View getView(int p, View cv, ViewGroup parent) {
            String mine = rows[p][2];
            boolean isMine = "1".equals(mine);

            int wpx = parent.getWidth() == 0 ? Ui.dp(ctx, 320) : parent.getWidth();
            int maxW = (int) (wpx * 0.76f);

            LinearLayout bubble = Ui.col(ctx);
            if (isMine) {
                bubble.setBackground(Ui.round(ctx, BUBBLE_OUT, 14));
            } else {
                bubble.setBackground(Ui.round(ctx, BUBBLE_IN, 14));
            }
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.setMargins(isMine ? Ui.dp(ctx,64) : Ui.dp(ctx,12),
                    Ui.dp(ctx,3), isMine ? Ui.dp(ctx,12) : Ui.dp(ctx,64), Ui.dp(ctx,3));
            bubble.setLayoutParams(lp);
            bubble.setGravity(isMine ? Gravity.RIGHT : Gravity.LEFT);

            String who = isMine
                    ? (Prefs.username(appCtx).isEmpty() ? "РІС‹" : Prefs.username(appCtx))
                    : rows[p][0];
            if (!isMine) {
                TextView whoTv = new TextView(ctx);
                whoTv.setText(who);
                whoTv.setTextSize(11);
                whoTv.setTextColor(Ui.TEXT2);
                whoTv.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,8), 0);
                whoTv.setGravity(Gravity.START);
                bubble.addView(whoTv);
            }

            TextView tv = new TextView(ctx);
            tv.setText(rows[p][1]);
            tv.setTextSize(14);
            tv.setTextColor(Ui.TEXT1);
            tv.setGravity(Gravity.START);
            tv.setPadding(Ui.dp(ctx,12), isMine ? Ui.dp(ctx,4) : Ui.dp(ctx,2),
                    Ui.dp(ctx,12), 0);
            bubble.addView(tv);

            TextView time = new TextView(ctx);
            time.setText(formatShortTime(rows[p].length > 4 ? rows[p][4] : ""));
            time.setTextSize(10);
            time.setTextColor(isMine ? 0xFF7A8FA8 : Ui.TEXT3);
            time.setGravity(Gravity.BOTTOM | Gravity.END);
            time.setPadding(0, Ui.dp(ctx,2), Ui.dp(ctx,10), Ui.dp(ctx,5));
            bubble.addView(time);
            return bubble;
        }
    }

    private String formatShortTime(String maybeTime) {
        if (maybeTime == null || maybeTime.isEmpty()) return "";
        try {
            java.text.SimpleDateFormat in = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss",
                    java.util.Locale.US);
            java.text.SimpleDateFormat out = new java.text.SimpleDateFormat("HH:mm",
                    java.util.Locale.getDefault());
            return out.format(in.parse(maybeTime));
        } catch (Exception e) {
            return "";
        }
    }
}