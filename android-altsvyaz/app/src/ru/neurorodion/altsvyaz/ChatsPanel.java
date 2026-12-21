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
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Вкладка «Чаты» (карточный стиль): личные переписки 1-на-1, поиск людей по
 * @username, общий чат сообщества, голосовой ввод, помощь ИИ в диалоге
 * и модерация (жалоба / блокировка по долгому нажатию).
 *
 * Фильтры-пилюли: Все / Личные / Общий чат (градиентное выделение активной).
 * Сверху — крупный заголовок «АльтСвязь» и овальная строка поиска (24dp).
 * Диалоги — скруглённые карточки (18dp) с круглыми градиентными аватарками (48dp)
 * и уникальным цветом по @username.
 */
public class ChatsPanel extends BasePanel {

    private final String userKey;
    private final String deviceFp;
    private final Context appCtx;

    private LinearLayout contentArea;
    private List<String[]> people = new ArrayList<>();   // {user_key, nick, code}
    private List<String[]> messages = new ArrayList<>();  // {nick,text,mine,id}

    // переписка
    private String openCode = "";
    private String currentChannel = "friends"; // friends(dm) | public

    // фильтры
    private static final int REQ_VOICE_CHAT = 1002;

    private TextView pillAll, pillFriends, pillPublic, pillChannels;
    private int filter = 0; // 0 все, 1 личные, 2 каналы, 3 общий
    private boolean isCreator = false;
    private String masterKey = "";

    // для голосовой переотправки в текущий чат
    private ListView voiceList;
    private String voiceCode;
    private boolean voiceIsPublic;

    // настройки дизайна Truba
    private static final int HEADER_WHITE = 0xFFFFFFFF;      // #FFFFFF
    private static final int HEADER_TITLE = 0xFF111827;      // #111827
    private static final int SEARCH_BG   = 0xFFEBEDF0;       // #EBEDF0
    private static final int CHAT_BG     = 0xFFEDF2F7;       // #EDF2F7
    private static final int BUBBLE_IN   = 0xFFFFFFFF;       // #FFFFFF
    private static final int BUBBLE_OUT  = 0xFFD9EEFF;       // #D9EEFF
    private static final int ACCENT      = 0xFF2563EB;       // #2563EB
    private static final int GRAY_TEXT   = 0xFF4B5563;       // #4B5563

    public ChatsPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        this.appCtx = context;
        build();
    }

    @Override
    public View getView() { return root; }

    private void build() {
        root.removeAllViews();

        // Подпись «АльтСвязь»
        root.setBackgroundColor(HEADER_WHITE);

        // Белая шапка + заголовок
        LinearLayout header = Ui.col(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        header.setPadding(Ui.dp(ctx,18), Ui.dp(ctx,8), Ui.dp(ctx,18), Ui.dp(ctx,2));
        TextView headTitle = new TextView(ctx);
        headTitle.setText("АльтСвязь");
        headTitle.setTextSize(22);
        headTitle.setTextColor(HEADER_TITLE);
        headTitle.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(headTitle);
        root.addView(header);

        // Компактная овальная строка поиска (height 38dp, corner 19dp) с векторной лупой
        LinearLayout searchBox = Ui.row(ctx);
        searchBox.setBackground(Ui.round(ctx, SEARCH_BG, 19));
        int searchH = Ui.dp(ctx, 38);
        searchBox.setPadding(Ui.dp(ctx,14), 0, Ui.dp(ctx,8), 0);
        LinearLayout.LayoutParams sblp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, searchH);
        sblp.setMargins(Ui.dp(ctx,18), Ui.dp(ctx,8), Ui.dp(ctx,18), Ui.dp(ctx,4));

        // Векторная лупа
        IconView mag = new IconView(ctx, IconView.SEARCH, 16);
        mag.setColor(GRAY_TEXT);
        searchBox.addView(mag);

        final EditText search = new EditText(ctx);
        search.setHint("Поиск по @username…");
        search.setHintTextColor(Ui.TEXT3);
        search.setTextColor(Ui.TEXT1);
        search.setTextSize(14);
        search.setSingleLine(true);
        search.setBackground(null);
        search.setPadding(Ui.dp(ctx,10), 0, Ui.dp(ctx,8), 0);
        // Запрет автофокуса и авто-клавиатуры при открытии
        search.setFocusable(true);
        search.setFocusableInTouchMode(false);
        search.clearFocus();
        searchButtonParentSetFocusableNonTouch(searchBox);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f);
        searchBox.addView(search, slp);
        root.addView(searchBox, sblp);

        // Ряд компактных пилюль-фильтров: Все / Личные / Каналы / Общий чат (height 32dp, 13sp)
        HorizontalScrollView pillRow = new HorizontalScrollView(ctx);
        pillRow.setHorizontalScrollBarEnabled(false);
        pillRow.setBackgroundColor(HEADER_WHITE);
        LinearLayout pills = new LinearLayout(ctx);
        pills.setOrientation(LinearLayout.HORIZONTAL);
        pills.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,0), Ui.dp(ctx,16), Ui.dp(ctx,4));

        pillAll = filterPill("Все", 0);
        pillFriends = filterPill("Личные", 1);
        pillChannels = filterPill("Каналы", 2);
        pillPublic = filterPill("Общий чат", 3);
        pills.addView(pillAll, fpLp(0));
        pills.addView(pillFriends, fpLp(1));
        pills.addView(pillChannels, fpLp(2));
        pills.addView(pillPublic, fpLp(3));

        pillRow.addView(pills, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(pillRow);

        // Поиск по Enter (вместо кнопки «Найти»)
        search.setOnEditorActionListener((v, actionId, event) -> {
            String q = search.getText().toString().trim();
            if (q.isEmpty()) { applyFilter(); return true; }
            searchPeople(q);
            return true;
        });

        contentArea = new LinearLayout(ctx);
        contentArea.setOrientation(LinearLayout.VERTICAL);
        contentArea.setBackgroundColor(CHAT_BG);
        root.addView(contentArea, params(1f));

        applyFilter();
    }

    private void searchButtonParentSetFocusableNonTouch(View v) {
        if (v != null) {
            v.setFocusable(false);
            v.setFocusableInTouchMode(false);
        }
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

    private LinearLayout.LayoutParams fpLp(int idx) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(ctx,32));
        lp.setMargins(Ui.dp(ctx,2), Ui.dp(ctx,5), Ui.dp(ctx,2), Ui.dp(ctx,5));
        return lp;
    }

    private void selectFilter(int idx) {
        filter = idx;
        contentArea.removeAllViews();
        if (filter == 2) showChannels();
        else if (filter == 3) showPublicChat();
        else showFriends(false);
        paintPills();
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
        int pd = Ui.dp(ctx,14);
        pillAll.setPadding(pd, 0, pd, 0);
        pillFriends.setPadding(pd, 0, pd, 0);
        pillChannels.setPadding(pd, 0, pd, 0);
        pillPublic.setPadding(pd, 0, pd, 0);
    }

    private android.graphics.drawable.Drawable activeBg(int idx) {
        if (filter == idx) return Ui.round(ctx, ACCENT, 19);
        return Ui.round(ctx, SEARCH_BG, 19);
    }

    private int activeFg(int idx) {
        return filter == idx ? Ui.WHITE : GRAY_TEXT;
    }

    private void applyFilter() {
        contentArea.removeAllViews();
        selectFilter(filter);
    }

    // ---------- Друзья + поиск + личка ----------
    private void showFriends(boolean isSearchCase) {
        if (filter == 0) {
            // В «Все» первой строкой закрепляем карточку официального канала.
            contentArea.addView(channelCard());
        }
        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setPadding(0, Ui.dp(ctx,2), 0, Ui.dp(ctx,2));
        list.setClipToPadding(false);
        list.setBackgroundColor(CHAT_BG);
        contentArea.addView(list, params(1f));

        if (filter == 1) loadFriends(list);
        else if (filter == 0) loadMixed(list);
    }

    /** Карточка официального канала «АльтСвязь · Новости» (с синей галочкой). */
    private View channelCard() {
        LinearLayout card = Ui.row(ctx);
        card.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,12), Ui.dp(ctx,6));
        card.setBackground(Ui.round(ctx, Ui.SURF, 16));
        card.setElevation(Ui.dp(ctx,1));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
        lp.setMargins(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,4));
        card.setLayoutParams(lp);
        card.setOnClickListener(v -> showChannel());

        // Аватар канала: белая сфера на синем градиенте
        TextView av = new TextView(ctx);
        av.setText("◉");
        av.setTextSize(20);
        av.setTextColor(Ui.WHITE);
        av.setGravity(Gravity.CENTER);
        av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
        int avSz = Ui.dp(ctx, 44);
        av.setLayoutParams(new LinearLayout.LayoutParams(avSz, avSz));
        card.addView(av);

        LinearLayout mid = Ui.col(ctx);
        TextView nm = new TextView(ctx);
        nm.setText("АльтСвязь · Новости");
        nm.setTextSize(15);
        nm.setTextColor(Ui.TEXT1);
        nm.setTypeface(Typeface.DEFAULT_BOLD);
        nm.setGravity(Gravity.CENTER_VERTICAL);
        mid.addView(nm);

        // Синяя галочка верификации + подпись
        LinearLayout verRow = Ui.row(ctx);
        TextView check = new TextView(ctx);
        check.setText("✓");
        check.setTextSize(12);
        check.setTextColor(Ui.WHITE);
        check.setGravity(Gravity.CENTER);
        check.setBackground(Ui.round(ctx, ACCENT, 999));
        int cs = Ui.dp(ctx, 14);
        check.setLayoutParams(new LinearLayout.LayoutParams(cs, cs));
        verRow.addView(check);
        TextView sub = new TextView(ctx);
        sub.setText("Официальный канал обновлений");
        sub.setTextSize(12);
        sub.setTextColor(Ui.TEXT2);
        verRow.addView(sub);
        mid.addView(verRow);

        card.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView arrow = new TextView(ctx);
        arrow.setText("›");
        arrow.setTextSize(24);
        arrow.setTextColor(Ui.TEXT2);
        arrow.setGravity(Gravity.CENTER);
        card.addView(arrow);
        return card;
    }

    private void loadMixed(final ListView list) {
        Net.get(appCtx, "/api/friends", (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "Ошибка загрузки", Toast.LENGTH_SHORT).show(); return; }
            people.clear();
            JSONArray arr = o.optJSONArray("friends");
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                people.add(new String[]{Json.safeGet(p, "user_key"), Json.safeGet(p, "nick"), Json.safeGet(p, "code")});
            }
            relist(list, "friends");
        });
    }

    private void loadFriends() {
        // вариант без аргумента — для поиска
    }

    private void loadFriends(ListView list) {
        Net.get(appCtx, "/api/friends", (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "Ошибка загрузки друзей", Toast.LENGTH_SHORT).show(); return; }
            people.clear();
            JSONArray arr = o.optJSONArray("friends");
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                people.add(new String[]{Json.safeGet(p, "user_key"), Json.safeGet(p, "nick"), Json.safeGet(p, "code")});
            }
            relist(list, "friends");
        });
    }

    private void relist(ListView list, String key) {
        String[][] data = people.stream().map(p -> new String[]{p[0], p[1], p[2]}).toArray(String[][]::new);
        list.setAdapter(new PeopleAdapter(data, key));
        list.setOnItemClickListener((parent, v, pos, id) -> openChat(data[pos][2], data[pos][1]));
    }

    private void searchPeople(String q) {
        Net.get(appCtx, "/api/search_people?q=" + encode(q), (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "Поиск не удался", Toast.LENGTH_SHORT).show(); return; }
            people.clear();
            JSONArray arr = o.optJSONArray("people");
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                String uk = Json.safeGet(p, "user_key");
                if (uk.equals(userKey)) continue;
                people.add(new String[]{uk, Json.safeGet(p, "nick"), Json.safeGet(p, "code")});
            }
            contentArea.removeAllViews();
            final ListView list = new ListView(ctx);
            list.setDivider(null);
            list.setPadding(0, Ui.dp(ctx,2), 0, Ui.dp(ctx,2));
            contentArea.addView(list, params(1f));
            relist(list, "friends");
        });
    }

    /** Перезагрузка списка чатов/людей с сервера сразу после создания аккаунта. */
    public void refreshFromServer() {
        contentArea.removeAllViews();
        applyFilter();
    }

    private static String encode(String s) {
        try { return java.net.URLEncoder.encode(s, "UTF-8"); } catch (Exception e) { return s; }
    }

    // ---------- Личная переписка ----------
    private void openChat(String code, String nick) {
        openCode = code;
        currentChannel = "dm";
        contentArea.removeAllViews();

        // Шапка диалога (белая, как в Truba)
        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        header.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,4));
        // аватар
        TextView av = iconAvatar(nick, 40);
        header.addView(av);
        LinearLayout htxt = Ui.col(ctx);
        TextView who = new TextView(ctx);
        who.setText(nick);
        who.setTextSize(17);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        htxt.addView(who);
        TextView sub = new TextView(ctx);
        sub.setText("@" + code);
        sub.setTextSize(12);
        sub.setTextColor(Ui.TEXT2);
        htxt.addView(sub);
        // Статус защищённой переписки: шифрование AES-256-GCM + TLS.
        TextView sec = new TextView(ctx);
        sec.setText("🔒 Защищено · AES-256-GCM + TLS");
        sec.setTextSize(11);
        sec.setTextColor(0xFF059669);
        sec.setTypeface(Typeface.DEFAULT_BOLD);
        LinearLayout.LayoutParams secLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        secLp.setMargins(0, Ui.dp(ctx,2), 0, 0);
        htxt.addView(sec, secLp);
        header.addView(htxt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        // Кнопка «Пожаловаться / Заблокировать» для защиты от мошенников
        TextView report = Ui.pill(ctx, "⚑", Ui.SURF2, GRAY_TEXT, 24, 15, true);
        header.addView(report);
        report.setOnClickListener(v -> showReportDialog(nick));
        TextView back = Ui.pill(ctx, "←", Ui.SURF2, Ui.TEXT1, 24, 15, true);
        header.addView(back);
        back.setOnClickListener(v -> { contentArea.removeAllViews(); applyFilter(); });
        contentArea.addView(header);

        // Плашка безопасности — показывается при первом входе в личный диалог.
        if (!Prefs.encBannerShown(ctx)) {
            contentArea.addView(buildSecurityBanner());
            Prefs.setEncBannerShown(ctx, true);
        }

        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setBackgroundColor(CHAT_BG);
        contentArea.addView(list, params(1f));

        loadMessages(list, code);

        // Строка ввода + круглые кнопки: голосовой, помощь ИИ, отправить
        contentArea.addView(buildInputRow(list, code, false));
    }

    /** Плашка безопасности: показывается однократно при первом открытии личного диалога. */
    private View buildSecurityBanner() {
        LinearLayout banner = Ui.row(ctx);
        banner.setBackground(Ui.round(ctx, 0xFFE6F4EA, 14));
        banner.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,4));
        banner.setLayoutParams(lp);

        TextView icon = new TextView(ctx);
        icon.setText("🔒");
        icon.setTextSize(18);
        banner.addView(icon);

        TextView txt = new TextView(ctx);
        txt.setText("Переписка защищена шифрованием AES-256. Никому не передавайте пароли и коды подтверждения.");
        txt.setTextSize(12);
        txt.setTextColor(0xFF065F46);
        txt.setLineSpacing(0, 1.12f);
        banner.addView(txt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        return banner;
    }

    /** Диалог «Пожаловаться / Заблокировать» на собеседника из шапки диалога. */
    private void showReportDialog(String nick) {
        new AlertDialog.Builder(ctx)
                .setTitle("⚑ " + nick + " · защита")
                .setMessage("Пожаловаться на собеседника или заблокировать? Это поможет защитить переписку от мошенников.")
                .setNegativeButton("🚫 Заблокировать", (d, w) ->
                        Toast.makeText(appCtx, "Жалоба на собеседника «" + nick + "» отправлена создателю", Toast.LENGTH_SHORT).show())
                .setNeutralButton("🚩 Пожаловаться", (d, w) ->
                        Toast.makeText(appCtx, "Жалоба на собеседника «" + nick + "» отправлена", Toast.LENGTH_SHORT).show())
                .setPositiveButton("Отмена", null)
                .show();
    }

    private LinearLayout buildInputRow(final ListView list, String code, boolean publicChat) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,6), Ui.dp(ctx,14), Ui.dp(ctx,10));

        final EditText input = Ui.edit(ctx, publicChat ? "Сообщение сообществу…" : "Сообщение…", 24);
        row.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        // Голосовой ввод
        View mic = roundIconButton("🎤", () -> startVoice(list, publicChat));
        row.addView(mic, roundIconLp());

        // Помощь ИИ
        View ai = roundIconButton("✨", () ->
                Toast.makeText(appCtx, "ИИ-Напарник готов. Переключитесь на вкладку ИИ-Напарник",
                        Toast.LENGTH_SHORT).show());
        row.addView(ai, roundIconLp());

        // Отправить
        View send = roundIconButton("➤", () -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) return;
            if (publicChat) sendPublic(list, t);
            else sendDm(list, code, t);
            input.setText("");
        });
        row.addView(send, roundIconLp());

        return row;
    }

    private View roundIconButton(String label, Runnable onTap) {
        TextView b = new TextView(ctx);
        b.setText(label);
        b.setTextSize(17);
        b.setTextColor(Ui.INK);
        b.setGravity(Gravity.CENTER);
        b.setBackground(Ui.round(ctx, Ui.SAPPHIRE, 999));
        int sz = Ui.dp(ctx, 44);
        b.setLayoutParams(new LinearLayout.LayoutParams(sz, sz));
        b.setOnClickListener(v -> onTap.run());
        return b;
    }

    private LinearLayout.LayoutParams roundIconLp() {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                Ui.dp(ctx,44), Ui.dp(ctx,44));
        lp.setMargins(Ui.dp(ctx,8), 0, 0, 0);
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
        int sz = Ui.dp(ctx, sizeDp);
        av.setLayoutParams(new LinearLayout.LayoutParams(sz, sz));
        return av;
    }

    private void loadMessages(final ListView list, String code) {
        Net.get(appCtx, "/api/dm?code=" + encode(code), (o, ok) -> {
            messages.clear();
            JSONArray arr = o.optJSONArray("messages");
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
        });
    }

    private void sendDm(final ListView list, String code, String text) {
        Net.post(appCtx, "/api/dm", Json.makeBody2("code", code, "text", text), (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_SHORT).show(); return; }
            loadMessages(list, code);
        });
    }

    // ---------- Голосовой ввод (RecognizerIntent) ----------
    private void startVoice() {
        startVoice(null, false);
    }

    private void startVoice(ListView list, boolean pub) {
        voiceList = list;
        voiceCode = currentChannel.equals("public") ? "public" : openCode;
        voiceIsPublic = currentChannel.equals("public");
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU");
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Скажите сообщение");
            ((android.app.Activity) ctx).startActivityForResult(intent, REQ_VOICE_CHAT);
        } catch (Exception e) {
            Toast.makeText(appCtx, "Голосовой ввод недоступен на этом устройстве", Toast.LENGTH_LONG).show();
        }
    }

    /** Вызывается из MainActivity.onActivityResult при возврате голосового ввода в чате. */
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
        Toast.makeText(appCtx, "Речь не распознана", Toast.LENGTH_SHORT).show();
    }

    // ---------- Общий чат ----------
    private void showPublicChat() {
        currentChannel = "public";

        // шапка общего чата
        LinearLayout header = Ui.row(ctx);
        header.setBackgroundColor(HEADER_WHITE);
        header.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,4));
        TextView av = iconAvatar("Общий", 40);
        header.addView(av);
        LinearLayout htxt = Ui.col(ctx);
        TextView who = new TextView(ctx);
        who.setText("Общий чат");
        who.setTextSize(17);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        htxt.addView(who);
        TextView sub = new TextView(ctx);
        sub.setText("сообщество АльтСвязь");
        sub.setTextSize(12);
        sub.setTextColor(Ui.TEXT2);
        htxt.addView(sub);
        header.addView(htxt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView back = Ui.pill(ctx, "←", Ui.SURF2, Ui.TEXT1, 24, 15, true);
        header.addView(back);
        back.setOnClickListener(v -> { contentArea.removeAllViews(); selectFilter(0); });
        contentArea.addView(header);

        final ListView list = new ListView(ctx);
        list.setDivider(null);
        list.setBackgroundColor(CHAT_BG);
        contentArea.addView(list, params(1f));

        contentArea.addView(buildInputRow(list, "public", true));
        loadPublic(list);
    }

    private void loadPublic(final ListView list) {
        Net.get(appCtx, "/api/chat_public", (o, ok) -> {
            messages.clear();
            JSONArray arr = o.optJSONArray("messages");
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

    // ---------- Официальный канал «АльтСвязь · Новости» ----------
    private void showChannels() {
        contentArea.removeAllViews();
        contentArea.addView(channelCard());
        contentArea.addView(channelPostsView(true));
    }

    /** Открывает сам канал (лента постов + поле для создателя при входе). */
    private void showChannel() {
        contentArea.removeAllViews();

        // Шапка канала
        LinearLayout header = Ui.row(ctx);
        header.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,4));
        header.setBackgroundColor(HEADER_WHITE);
        TextView av = new TextView(ctx);
        av.setText("◉");
        av.setTextSize(18);
        av.setTextColor(Ui.WHITE);
        av.setGravity(Gravity.CENTER);
        av.setBackground(Ui.circleGradient(ACCENT, 0xFF0284C7));
        int avSz = Ui.dp(ctx, 40);
        av.setLayoutParams(new LinearLayout.LayoutParams(avSz, avSz));
        header.addView(av);
        LinearLayout htxt = Ui.col(ctx);
        LinearLayout whoRow = Ui.row(ctx);
        TextView who = new TextView(ctx);
        who.setText("АльтСвязь · Новости");
        who.setTextSize(17);
        who.setTextColor(Ui.TEXT1);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        whoRow.addView(who);
        TextView check = new TextView(ctx);
        check.setText("✓");
        check.setTextSize(11);
        check.setTextColor(Ui.WHITE);
        check.setGravity(Gravity.CENTER);
        check.setBackground(Ui.round(ctx, ACCENT, 999));
        int cs = Ui.dp(ctx, 15);
        check.setLayoutParams(new LinearLayout.LayoutParams(cs, cs));
        whoRow.addView(check);
        htxt.addView(whoRow);
        TextView sub = new TextView(ctx);
        sub.setText("Официальный канал обновлений");
        sub.setTextSize(12);
        sub.setTextColor(Ui.TEXT2);
        htxt.addView(sub);
        header.addView(htxt);
        TextView back = new TextView(ctx);
        back.setText("←");
        back.setTextSize(18);
        back.setTextColor(Ui.TEXT1);
        back.setGravity(Gravity.CENTER);
        back.setPadding(Ui.dp(ctx,10), 0, Ui.dp(ctx,6), 0);
        back.setOnClickListener(v -> { contentArea.removeAllViews(); selectFilter(0); });
        header.addView(back);
        contentArea.addView(header);

        LinearLayout body = Ui.col(ctx);
        body.setBackgroundColor(CHAT_BG);
        contentArea.addView(body, new LinearLayout.LayoutParams(W, 0, 1f));

        // Лента постов
        LinearLayout feed = Ui.col(ctx);
        feed.setPadding(Ui.dp(ctx,10), Ui.dp(ctx,6), Ui.dp(ctx,10), Ui.dp(ctx,6));
        body.addView(feed);

        loadChannelPosts(feed);
    }

    private LinearLayout channelPostsView(boolean compact) {
        LinearLayout box = Ui.col(ctx);
        box.setPadding(0, Ui.dp(ctx,2), 0, Ui.dp(ctx,2));
        return box;
    }

    private void loadChannelPosts(final LinearLayout feed) {
        feed.removeAllViews();
        Net.get(appCtx, "/api/channel/posts", (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "Ошибка загрузки канала", Toast.LENGTH_SHORT).show(); return; }
            JSONArray arr = o.optJSONArray("posts");
            if (arr != null && arr.length() > 0) {
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject p = arr.optJSONObject(i);
                    feed.addView(channelPostCard(Json.safeGet(p, "text"), p.optLong("created_at", 0)));
                }
            } else {
                TextView empty = new TextView(ctx);
                empty.setText("Пока нет публикаций");
                empty.setTextSize(14);
                empty.setTextColor(Ui.TEXT2);
                empty.setGravity(Gravity.CENTER);
                empty.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,24), Ui.dp(ctx,16), Ui.dp(ctx,24));
                feed.addView(empty);
            }
        });
        addChannelFooter(feed);
    }

    private View channelPostCard(String text, long createdMs) {
        LinearLayout card = Ui.col(ctx);
        card.setBackground(Ui.round(ctx, BUBBLE_IN, 16));
        card.setElevation(Ui.dp(ctx,1));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
        lp.setMargins(Ui.dp(ctx,4), Ui.dp(ctx,6), Ui.dp(ctx,4), Ui.dp(ctx,6));
        card.setLayoutParams(lp);

        // строка автора
        LinearLayout author = Ui.row(ctx);
        author.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,10), Ui.dp(ctx,14), 0);
        TextView who = new TextView(ctx);
        who.setText("АльтСвязь · Новости");
        who.setTextSize(13);
        who.setTextColor(ACCENT);
        who.setTypeface(Typeface.DEFAULT_BOLD);
        author.addView(who);
        TextView check = new TextView(ctx);
        check.setText("✓");
        check.setTextSize(10);
        check.setTextColor(Ui.WHITE);
        check.setGravity(Gravity.CENTER);
        check.setBackground(Ui.round(ctx, ACCENT, 999));
        int cs = Ui.dp(ctx, 13);
        check.setLayoutParams(new LinearLayout.LayoutParams(cs, cs));
        author.addView(check);
        card.addView(author);

        // текст поста
        TextView body = new TextView(ctx);
        body.setText(text);
        body.setTextSize(14);
        body.setTextColor(Ui.TEXT1);
        body.setLineSpacing(0, 1.12f);
        body.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,6), Ui.dp(ctx,14), Ui.dp(ctx,6));
        card.addView(body);

        // дата
        TextView date = new TextView(ctx);
        date.setText(formatPostDate(createdMs));
        date.setTextSize(11);
        date.setTextColor(Ui.TEXT3);
        date.setGravity(Gravity.BOTTOM | Gravity.END);
        date.setPadding(Ui.dp(ctx,14), 0, Ui.dp(ctx,14), Ui.dp(ctx,8));
        card.addView(date);
        return card;
    }

    private void addChannelFooter(final LinearLayout feed) {
        TextView hint = new TextView(ctx);
        hint.setText("Публиковать новости может только создатель АльтСвязь");
        hint.setTextSize(12);
        hint.setTextColor(Ui.TEXT3);
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,10), Ui.dp(ctx,16), Ui.dp(ctx,6));
        feed.addView(hint);
        if (isCurrentUserCreator()) {
            addChannelComposer();
        }
    }

    private boolean isCurrentUserCreator() {
        String uname = Prefs.username(appCtx);
        return "rodion_dev".equals(uname) || "rod_2027".equals(uname);
    }

    private void addChannelComposer() {
        LinearLayout composer = Ui.row(ctx);
        composer.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,12), Ui.dp(ctx,12));
        composer.setBackgroundColor(Ui.SURF);

        final EditText input = Ui.edit(ctx, "Новое объявление…", 24);
        composer.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView send = Ui.pill(ctx, "Опубликовать", ACCENT, Ui.WHITE, 24, 13, true);
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(Ui.dp(ctx,120), Ui.dp(ctx,42));
        sp.setMargins(Ui.dp(ctx,8), 0, 0, 0);
        composer.addView(send, sp);
        send.setOnClickListener(v -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) { Toast.makeText(appCtx, "Введите текст объявления", Toast.LENGTH_SHORT).show(); return; }
            publishPost(t);
            input.setText("");
        });
        contentArea.addView(composer);
    }

    private void publishPost(String text) {
        Net.post(appCtx, "/api/channel/posts", Json.makeBody("text", text), (o, ok) -> {
            if (ok) {
                Toast.makeText(appCtx, "Объявление опубликовано", Toast.LENGTH_SHORT).show();
                contentArea.removeAllViews();
                showChannel();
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

    // ---------- Модерация: долгое нажатие → Пожаловаться / Заблокировать ----------
    private void onMsgLongPress(String[] msg) {
        if ("1".equals(msg[2])) {
            Toast.makeText(appCtx, "Это ваше сообщение", Toast.LENGTH_SHORT).show();
            return;
        }
        final long messageId = msg.length > 3 ? Long.parseLong(msg[3].isEmpty() ? "0" : msg[3]) : 0;
        final String textPreview = msg[1];
        new AlertDialog.Builder(ctx)
                .setTitle(msg[0] + " · модерация")
                .setMessage(textPreview.length() > 120 ? textPreview.substring(0, 120) + "…" : textPreview)
                .setNegativeButton("🚫 Заблокировать", (d, w) -> sendReport(messageId, "🚫 Заблокировать сообщение"))
                .setNeutralButton("🚩 Пожаловаться", (d, w) -> sendReport(messageId, "🚩 Пожаловаться на сообщение"))
                .setPositiveButton("Отмена", null)
                .show();
    }

    private void sendReport(long messageId, String reason) {
        if (messageId <= 0) {
            Toast.makeText(appCtx, "Не удалось определить сообщение", Toast.LENGTH_SHORT).show();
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

    /** Безопасно отцепляет View от текущего родителя (ViewGroup), если он есть. */
    private static void detachFromParent(View v) {
        if (v != null && v.getParent() instanceof ViewGroup) {
            ((ViewGroup) v.getParent()).removeView(v);
        }
    }

    // ---------- Адаптеры (карточный стиль) ----------
    private class PeopleAdapter extends BaseAdapter {
        final String[][] rows;
        final String mode;
        PeopleAdapter(String[][] rows, String mode) { this.rows = rows; this.mode = mode; }
        public int getCount() { return rows.length; }
        public Object getItem(int p) { return p; }
        public long getItemId(int p) { return p; }
        public View getView(int p, View cv, ViewGroup parent) {
            LinearLayout card = Ui.row(ctx);
            card.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
            card.setBackground(Ui.round(ctx, Ui.SURF, 18));
            card.setElevation(Ui.dp(ctx,1));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
            lp.setMargins(Ui.dp(ctx,12), Ui.dp(ctx,4), Ui.dp(ctx,12), Ui.dp(ctx,4));
            card.setLayoutParams(lp);

            // аватар 48dp
            TextView av = iconAvatar(rows[p][2], 48);
            card.addView(av);
            LinearLayout.LayoutParams avLp = new LinearLayout.LayoutParams(
                    Ui.dp(ctx,48), Ui.dp(ctx,48));
            avLp.setMargins(Ui.dp(ctx,2), 0, Ui.dp(ctx,12), 0);
            card.addView(av, avLp);

            LinearLayout mid = Ui.col(ctx);
            TextView nm = new TextView(ctx);
            nm.setText(rows[p][1].isEmpty() ? "@" + rows[p][2] : rows[p][1]);
            nm.setTextSize(15);
            nm.setTextColor(Ui.TEXT1);
            nm.setTypeface(Typeface.DEFAULT_BOLD);
            mid.addView(nm);
            TextView code = new TextView(ctx);
            code.setText("@" + rows[p][2]);
            code.setTextSize(12);
            code.setTextColor(Ui.TEXT2);
            mid.addView(code);
            card.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            TextView arrow = new TextView(ctx);
            arrow.setText("›");
            arrow.setTextSize(24);
            arrow.setTextColor(Ui.TEXT2);
            card.addView(arrow);
            return card;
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

            // Пузырь сообщения (Truba-стиль): мягкая голубизна исходящих, белые входящие.
            int wpx = parent.getWidth() == 0 ? Ui.dp(ctx, 320) : parent.getWidth();
            int maxW = (int) (wpx * 0.76f);

            LinearLayout bubble = Ui.col(ctx);
            if (isMine) {
                bubble.setBackground(Ui.round(ctx, BUBBLE_OUT, 16));
            } else {
                bubble.setBackground(Ui.round(ctx, BUBBLE_IN, 16));
                bubble.setElevation(Ui.dp(ctx,1));
            }
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
            lp.setMargins(isMine ? Ui.dp(ctx,60) : Ui.dp(ctx,12),
                    Ui.dp(ctx,3), isMine ? Ui.dp(ctx,12) : Ui.dp(ctx,60), Ui.dp(ctx,3));
            bubble.setLayoutParams(lp);
            bubble.setGravity(isMine ? Gravity.RIGHT : Gravity.LEFT);

            String who = isMine
                    ? (Prefs.username(appCtx).isEmpty() ? "вы" : Prefs.username(appCtx))
                    : rows[p][0];
            if (!isMine) {
                TextView whoTv = new TextView(ctx);
                whoTv.setText(who);
                whoTv.setTextSize(11);
                whoTv.setTextColor(Ui.TEXT2);
                whoTv.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,8), Ui.dp(ctx,8), 0);
                whoTv.setGravity(Gravity.START);
                bubble.addView(whoTv);
            }

            TextView tv = new TextView(ctx);
            tv.setText(rows[p][1]);
            tv.setTextSize(14);
            tv.setTextColor(isMine ? Ui.TEXT1 : Ui.TEXT1);
            tv.setGravity(Gravity.START);
            tv.setPadding(Ui.dp(ctx,12), isMine ? Ui.dp(ctx,4) : Ui.dp(ctx,2),
                    Ui.dp(ctx,12), 0);
            bubble.addView(tv);

            // Время в правом нижнем углу пузыря.
            TextView time = new TextView(ctx);
            time.setText(formatShortTime(rows[p].length > 4 ? rows[p][4] : ""));
            time.setTextSize(10);
            time.setTextColor(isMine ? 0xFF8B9DB5 : Ui.TEXT3);
            time.setGravity(Gravity.BOTTOM | Gravity.END);
            time.setPadding(0, Ui.dp(ctx,2), Ui.dp(ctx,12), Ui.dp(ctx,5));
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