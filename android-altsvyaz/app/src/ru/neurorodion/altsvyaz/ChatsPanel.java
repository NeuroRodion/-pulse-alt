package ru.neurorodion.altsvyaz;

import android.app.AlertDialog;
import android.content.Context;
import android.graphics.Typeface;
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
 * Вкладка «Чаты»: личные переписки 1-на-1, поиск людей по @username,
 * общий чат сообщества и кнопка «✨ Помощь ИИ» в диалоге.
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
        TextView title = text("💬 Чаты", 22, 0xFFFFFFFF, true);
        root.addView(title);

        // Вкладки переключения: Друзья / Общий чат
        HorizontalScrollView tabs = new HorizontalScrollView(ctx);
        LinearLayout tabRow = new LinearLayout(ctx);
        tabRow.setOrientation(LinearLayout.HORIZONTAL);
        tabRow.setPadding(dp(16), dp(4), dp(16), dp(4));

        final TextView friendsTab = chip("👥 Друзья", true, null);
        final TextView publicTab = chip("🌍 Общий чат", false, null);
        friendsTab.setOnClickListener(v -> { showTab(0); });
        publicTab.setOnClickListener(v -> { showTab(1); });
        tabRow.addView(friendsTab);
        tabRow.addView(publicTab);

        tabs.addView(tabRow, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(tabs);

        contentArea = new LinearLayout(ctx);
        contentArea.setOrientation(LinearLayout.VERTICAL);
        root.addView(contentArea, params(1f));

        showFriends();
    }

    private TextView chip(String label, boolean active, Runnable onTap) {
        TextView c = new TextView(ctx);
        c.setText(label);
        c.setTextSize(14);
        c.setTypeface(Typeface.DEFAULT_BOLD);
        c.setTextColor(active ? 0xFF0B1220 : 0xFF94A3B8);
        c.setBackgroundColor(active ? 0xFFFBBF24 : 0xFF16233D);
        c.setPadding(dp(14), dp(8), dp(14), dp(8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(4), dp(4), dp(4), dp(4));
        c.setLayoutParams(lp);
        c.setOnClickListener(v -> onTap.run());
        return c;
    }

    private void showTab(int which) {
        contentArea.removeAllViews();
        if (which == 0) showFriends(); else showPublicChat();
    }

    // ---------- Друзья + поиск + личка ----------
    private void showFriends() {
        // Поиск
        LinearLayout searchRow = new LinearLayout(ctx);
        searchRow.setOrientation(LinearLayout.HORIZONTAL);
        searchRow.setPadding(dp(16), dp(6), dp(16), dp(6));

        final EditText search = new EditText(ctx);
        search.setHint("Поиск по @username…");
        search.setHintTextColor(0xFF64748B);
        search.setTextColor(0xFFFFFFFF);
        search.setSingleLine(true);
        search.setBackgroundColor(0xFF16233D);
        search.setPadding(dp(12), dp(8), dp(12), dp(8));
        searchRow.addView(search, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView find = chip("Найти", true, () -> {
            String q = search.getText().toString().trim();
            if (q.isEmpty()) { loadFriends(); return; }
            searchPeople(q);
        });
        find.setTextColor(0xFF0B1220);
        searchRow.addView(find, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        contentArea.addView(searchRow);

        // Список друзей
        final ListView list = new ListView(ctx);
        list.setDivider(null);
        contentArea.addView(list, params(1f));

        loadFriends(list);
    }

    private void relist(ListView list, String key) {
        String[][] data = people.stream().map(p -> new String[]{p[0], p[1], p[2]}).toArray(String[][]::new);
        list.setAdapter(new PeopleAdapter(data, key));
        list.setOnItemClickListener((parent, v, pos, id) -> openChat(data[pos][2], data[pos][1]));
    }

    private void loadFriends() {
        Net.get(appCtx, "/api/friends", (o, ok) -> {
            // Перенаправим результат в текущий лист
            if (!ok) { Toast.makeText(appCtx, "Ошибка загрузки друзей", Toast.LENGTH_SHORT).show(); return; }
            people.clear();
            JSONArray arr = o.optJSONArray("friends");
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject p = arr.optJSONObject(i);
                people.add(new String[]{Json.safeGet(p, "user_key"), Json.safeGet(p, "nick"), Json.safeGet(p, "code")});
            }
            // Перерисовать текущий view со списком
            LinearLayout parent = contentArea;
            // ищем ListView
            for (int i = 0; i < parent.getChildCount(); i++) {
                if (parent.getChildAt(i) instanceof ListView) {
                    relist((ListView) parent.getChildAt(i), "friends");
                    break;
                }
            }
        });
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
            for (int i = 0; i < contentArea.getChildCount(); i++) {
                if (contentArea.getChildAt(i) instanceof ListView) {
                    relist((ListView) contentArea.getChildAt(i), "friends");
                    break;
                }
            }
        });
    }

    private static String encode(String s) {
        try { return java.net.URLEncoder.encode(s, "UTF-8"); } catch (Exception e) { return s; }
    }

    // ---------- Личная переписка ----------
    private void openChat(String code, String nick) {
        openCode = code;
        currentChannel = "dm";
        contentArea.removeAllViews();

        TextView hdr = text(nick, 18, 0xFFFBBF24, true);
        hdr.setPadding(dp(16), dp(8), dp(16), dp(4));
        contentArea.addView(hdr);

        TextView back = text("← Назад", 14, 0xFF94A3B8, false);
        back.setPadding(dp(16), dp(0), dp(16), dp(4));
        back.setOnClickListener(v -> { contentArea.removeAllViews(); showFriends(); });
        contentArea.addView(back);

        final ListView list = new ListView(ctx);
        list.setDivider(null);
        contentArea.addView(list, params(1f));

        loadMessages(list, code);

        // ввод сообщения
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(dp(12), dp(6), dp(12), dp(10));
        final EditText input = new EditText(ctx);
        input.setHint("Сообщение…");
        input.setHintTextColor(0xFF64748B);
        input.setTextColor(0xFFFFFFFF);
        input.setSingleLine(true);
        input.setBackgroundColor(0xFF16233D);
        input.setPadding(dp(12), dp(8), dp(12), dp(8));
        row.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView send = chip("➤", true, () -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) return;
            sendDm(list, code, t);
            input.setText("");
        });
        send.setTextColor(0xFF0B1220);
        row.addView(send, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        contentArea.addView(row);

        // Кнопка «✨ Помощь ИИ» в диалоге
        TextView aiBtn = button("✨ Помощь ИИ в этом диалоге", () ->
                Toast.makeText(appCtx, "ИИ-Напарник готов помочь. Переключитесь на вкладку ✨ ИИ", Toast.LENGTH_SHORT).show());
        contentArea.addView(aiBtn);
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
                messages.add(new String[]{nick, text, mine ? "1" : "0", String.valueOf(id)});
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

    // ---------- Общий чат ----------
    private void showPublicChat() {
        currentChannel = "public";
        final ListView list = new ListView(ctx);
        list.setDivider(null);
        contentArea.addView(list, params(1f));

        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(dp(12), dp(6), dp(12), dp(10));
        final EditText input = new EditText(ctx);
        input.setHint("Сообщение сообществу…");
        input.setHintTextColor(0xFF64748B);
        input.setTextColor(0xFFFFFFFF);
        input.setSingleLine(true);
        input.setBackgroundColor(0xFF16233D);
        input.setPadding(dp(12), dp(8), dp(12), dp(8));
        row.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView send = chip("➤", true, () -> {
            String t = input.getText().toString().trim();
            if (t.isEmpty()) return;
            sendPublic(list, t);
            input.setText("");
        });
        send.setTextColor(0xFF0B1220);
        row.addView(send, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        contentArea.addView(row);

        // Автообновление
        loadPublic(list);
    }

    private void loadPublic(final ListView list) {
        Net.get(appCtx, "/api/chat_public", (o, ok) -> {
            messages.clear();
            JSONArray arr = o.optJSONArray("messages");
            if (arr != null) for (int i = 0; i < arr.length(); i++) {
                JSONObject m = arr.optJSONObject(i);
                messages.add(new String[]{Json.safeGet(m, "nick"), Json.safeGet(m, "text"),
                        m.optBoolean("mine", false) ? "1" : "0", String.valueOf(m.optLong("id", 0))});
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

    // ---------- Модерация: долгое нажатие → Пожаловаться / Заблокировать ----------
    private void onMsgLongPress(String[] msg) {
        // msg = {nick, text, mine, id}; модерация только на чужие сообщения.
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

    // ---------- Адаптеры ----------
    private class PeopleAdapter extends BaseAdapter {
        final String[][] rows;
        final String mode;
        PeopleAdapter(String[][] rows, String mode) { this.rows = rows; this.mode = mode; }
        public int getCount() { return rows.length; }
        public Object getItem(int p) { return p; }
        public long getItemId(int p) { return p; }
        public View getView(int p, View cv, ViewGroup parent) {
            TextView tv = new TextView(ctx);
            tv.setText("@" + rows[p][2] + "  —  " + rows[p][1]);
            tv.setTextSize(15);
            tv.setTextColor(0xFFFFFFFF);
            tv.setPadding(dp(20), dp(14), dp(20), dp(14));
            tv.setBackgroundColor(0xFF101A2E);
            return tv;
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
            TextView tv = new TextView(ctx);
            tv.setText((isMine ? "@" + (Prefs.username(appCtx).isEmpty() ? "вы" : Prefs.username(appCtx)) : rows[p][0]) + "\n" + rows[p][1]);
            tv.setTextSize(14);
            tv.setTextColor(isMine ? 0xFFFBBF24 : 0xFFFFFFFF);
            tv.setGravity(isMine ? android.view.Gravity.RIGHT : android.view.Gravity.LEFT);
            tv.setPadding(dp(20), dp(10), dp(20), dp(10));
            return tv;
        }
    }
}