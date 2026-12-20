package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.speech.RecognizerIntent;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Вкладка «✨ ИИ-Напарник»: карманный ИИ с быстрыми подсказками и
 * голосовым вводом (RecognizerIntent / стандартный диалог Android).
 */
public class AIPanel extends BasePanel {

    private static final int REQ_VOICE = 1001;

    private final Context appCtx;
    private final Activity activity;
    private final String userKey;
    private final String deviceFp;

    private LinearLayout historyArea;
    private ScrollView scroll;
    private final StringBuilder historyJson = new StringBuilder("[");

    private static final String[] QUICK = {
            "Напиши приветственное сообщение для Telegram-канала",
            "Придумай название для стартапа",
            "Составь план на день",
            "Объясни, что такое юникод",
            "Напиши продающий пост о чат-боте",
            "Переведи 'АльтСвязь — это круто' на английский"
    };

    public AIPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        this.activity = (Activity) context;
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        build();
    }

    private void build() {
        TextView title = text("✨ ИИ-Напарник", 22, 0xFFFFFFFF, true);
        root.addView(title);
        TextView sub = text("Карманный ИИ: спросите или используйте голосовой ввод.",
                13, 0xFF94A3B8, false);
        root.addView(sub);

        // Быстрые подсказки
        HorizontalScrollView chips = new HorizontalScrollView(ctx);
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(dp(16), dp(6), dp(16), dp(6));
        for (String q : QUICK) {
            TextView c = new TextView(ctx);
            c.setText(q);
            c.setTextSize(13);
            c.setTextColor(0xFFFBBF24);
            c.setBackgroundColor(0xFF16233D);
            c.setPadding(dp(12), dp(8), dp(12), dp(8));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.setMargins(dp(4), dp(4), dp(4), dp(4));
            c.setLayoutParams(lp);
            c.setOnClickListener(v -> send(q, true));
            row.addView(c);
        }
        chips.addView(row, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(chips);

        // История (скролл)
        scroll = new ScrollView(ctx);
        historyArea = new LinearLayout(ctx);
        historyArea.setOrientation(LinearLayout.VERTICAL);
        historyArea.setPadding(dp(16), dp(6), dp(16), dp(6));
        scroll.addView(historyArea, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, params(1f));

        addHistory("АльтСвязь ИИ", "Привет! Я ваш ИИ-напарник. Задайте вопрос или нажмите 🎤.", false);

        // Ввод + микрофон
        LinearLayout rowIn = new LinearLayout(ctx);
        rowIn.setOrientation(LinearLayout.HORIZONTAL);
        rowIn.setPadding(dp(12), dp(6), dp(12), dp(10));
        final EditText input = new EditText(ctx);
        input.setHint("Задайте вопрос ИИ…");
        input.setHintTextColor(0xFF64748B);
        input.setTextColor(0xFFFFFFFF);
        input.setSingleLine(true);
        input.setBackgroundColor(0xFF16233D);
        input.setPadding(dp(12), dp(8), dp(12), dp(8));
        rowIn.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView mic = chip("🎤", () -> startVoice());
        rowIn.addView(mic, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        TextView send = chip("➤", () -> {
            String t = input.getText().toString().trim();
            input.setText("");
            if (!t.isEmpty()) send(t, false);
        });
        rowIn.addView(send, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(rowIn);
    }

    private TextView chip(String label, Runnable onTap) {
        TextView c = new TextView(ctx);
        c.setText(label);
        c.setTextSize(15);
        c.setTypeface(Typeface.DEFAULT_BOLD);
        c.setTextColor(0xFF0B1220);
        c.setBackgroundColor(0xFFFBBF24);
        c.setPadding(dp(14), dp(10), dp(14), dp(10));
        c.setOnClickListener(v -> onTap.run());
        return c;
    }

    private void addHistory(String who, String text, boolean mine) {
        TextView tv = new TextView(ctx);
        tv.setText(who + "\n" + text);
        tv.setTextSize(14);
        tv.setTextColor(mine ? 0xFFFBBF24 : 0xFFFFFFFF);
        tv.setBackgroundColor(mine ? 0xFF1a243a : 0xFF16233D);
        tv.setPadding(dp(12), dp(8), dp(12), dp(8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(6), 0, dp(6));
        tv.setLayoutParams(lp);
        historyArea.addView(tv);
        scroll.post(() -> scroll.fullScroll(ScrollView.FOCUS_DOWN));
    }

    private void send(final String text, boolean fromChip) {
        addHistory("Ты", text, true);
        Net.post(appCtx, "/api/chat", Json.makeBody2("message", text, "model", "gigachat"), (o, ok) -> {
            if (ok) {
                addHistory("АльтСвязь ИИ", Json.safeGet(o, "reply").isEmpty() ? "(пустой ответ)" : Json.safeGet(o, "reply"), false);
            } else {
                addHistory("АльтСвязь ИИ", "Ошибка: " + Json.safeGet(o, "error"), false);
            }
        });
    }

    private void startVoice() {
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU");
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Скажите сообщение для ИИ");
            activity.startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            Toast.makeText(appCtx, "Голосовой ввод недоступен на этом устройстве", Toast.LENGTH_LONG).show();
        }
    }

    /**
     * Вызывается MainActivity.onActivityResult при возврате голосового ввода.
     */
    public void onVoiceResult(int resultCode, Intent data) {
        if (resultCode == Activity.RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                send(matches.get(0), false);
                return;
            }
        }
        Toast.makeText(appCtx, "Речь не распознана", Toast.LENGTH_SHORT).show();
    }
}