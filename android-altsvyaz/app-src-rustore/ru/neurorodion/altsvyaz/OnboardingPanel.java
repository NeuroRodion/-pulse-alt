package ru.neurorodion.altsvyaz;

import android.app.ProgressDialog;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Экран первого запуска: выбор уникального @username и отображаемого имени.
 * Сохраняется в SharedPreferences.
 */
public class OnboardingPanel extends BasePanel {

    public interface DoneListener { void onDone(); }

    private final DoneListener doneListener;

    public OnboardingPanel(android.content.Context context, DoneListener listener) {
        super(context);
        this.doneListener = listener;
        build();
    }

    private void build() {
        root.setBackgroundColor(Ui.BG);
        root.setPadding(Ui.dp(ctx,20), Ui.dp(ctx,40), Ui.dp(ctx,20), Ui.dp(ctx,20));
        root.setGravity(android.view.Gravity.TOP);

        LinearLayout logoRow = Ui.row(ctx);
        TextView logoMark = new TextView(ctx);
        logoMark.setText("✦");
        logoMark.setTextSize(34);
        logoMark.setTextColor(Ui.GOLD);
        logoRow.addView(logoMark);
        logoMark.setPadding(0, 0, Ui.dp(ctx,8), 0);
        TextView brand = new TextView(ctx);
        brand.setText("АльтСвязь");
        brand.setTextSize(30);
        brand.setTextColor(Ui.TEXT1);
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        logoRow.addView(brand);
        root.addView(logoRow);

        TextView sub = new TextView(ctx);
        sub.setText("Настоящий мессенджер с ИИ. Начните с уникального @username.");
        sub.setTextSize(15);
        sub.setTextColor(Ui.TEXT2);
        sub.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,10), Ui.dp(ctx,2), Ui.dp(ctx,14));
        root.addView(sub);

        TextView tName = new TextView(ctx);
        tName.setText("@username");
        tName.setTextSize(15);
        tName.setTextColor(Ui.TEXT1);
        tName.setTypeface(Typeface.DEFAULT_BOLD);
        tName.setPadding(Ui.dp(ctx,0), Ui.dp(ctx,24), Ui.dp(ctx,0), Ui.dp(ctx,4));
        root.addView(tName);

        EditText username = input("например, rodion_2026");
        root.addView(username);

        TextView tDisplay = new TextView(ctx);
        tDisplay.setText("Отображаемое имя");
        tDisplay.setTextSize(15);
        tDisplay.setTextColor(Ui.TEXT1);
        tDisplay.setTypeface(Typeface.DEFAULT_BOLD);
        tDisplay.setPadding(Ui.dp(ctx,0), Ui.dp(ctx,14), Ui.dp(ctx,0), Ui.dp(ctx,4));
        root.addView(tDisplay);

        EditText display = input("Ваше имя");
        root.addView(display);

        TextView note = new TextView(ctx);
        note.setText("4–20 символов: латиница a-z, цифры, _ Уникален у всех.");
        note.setTextSize(12);
        note.setTextColor(Ui.TEXT3);
        note.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,6), Ui.dp(ctx,2), Ui.dp(ctx,10));
        root.addView(note);

        TextView go = Ui.pill(ctx, "✨ Создать аккаунт", Ui.GOLD, Ui.INK, 999, 15, true);
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(W, H);
        glp.setMargins(0, Ui.dp(ctx,10), 0, Ui.dp(ctx,10));
        go.setLayoutParams(glp);
        go.setOnClickListener(v -> submit(username, display));
        root.addView(go);
    }

    private EditText input(String hint) {
        EditText et = new EditText(ctx);
        et.setHint(hint);
        et.setHintTextColor(Ui.TEXT3);
        et.setTextColor(Ui.TEXT1);
        et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                & ~InputType.TYPE_TEXT_VARIATION_PASSWORD);
        et.setSingleLine(true);
        et.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,12), Ui.dp(ctx,16), Ui.dp(ctx,12));
        et.setBackground(Ui.round(ctx, Ui.SURF2, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,4));
        et.setLayoutParams(lp);
        return et;
    }

    private void submit(EditText u, EditText d) {
        final String uname = u.getText().toString().trim().toLowerCase();
        final String dname = d.getText().toString().trim();
        if (!uname.matches("^[a-z0-9_]{4,20}$")) {
            Toast.makeText(ctx, "Некорректный @username (4–20, a-z0-9_)", Toast.LENGTH_SHORT).show();
            return;
        }
        final ProgressDialog pd = ProgressDialog.show(ctx, "", "Создание профиля…", true);

        new Thread(() -> {
            String userKey = Prefs.userKey(ctx);
            String fp = Prefs.deviceFp(ctx);
            String body = Json.makeBody2("username", uname, "display_name", dname);
            String raw = ApiClient.request("POST", "/api/chat/profile/set_username", body, userKey, fp);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) ctx).runOnUiThread(() -> {
                pd.dismiss();
                if (ok) {
                    Prefs.setUsername(ctx, uname);
                    Prefs.setDisplayName(ctx, dname.isEmpty() ? uname : dname);
                    Toast.makeText(ctx, "Добро пожаловать, @" + uname + "!", Toast.LENGTH_SHORT).show();
                    if (doneListener != null) doneListener.onDone();
                } else {
                    Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                }
            });
        }).start();
    }
}