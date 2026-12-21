package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Вкладка для RuStore здесь не выводится (в MainActivity у сборки RUSTORE_BUILD=true
 * всего 3 вкладки: Чаты, ИИ-Напарник, Настройки). Данный класс оставлен как
 * контракт компиляции и НЕ содержит никаких упоминаний платных подписок/оплат.
 */
public class ProPanel extends BasePanel {

    private final Context appCtx;
    private LinearLayout statusArea;

    public ProPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        build();
    }

    private void build() {
        root.setBackgroundColor(Ui.BG);
        TextView title = new TextView(ctx);
        title.setText("Возможности АльтСвязь");
        title.setTextSize(20);
        title.setTextColor(Ui.TEXT1);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setPadding(Ui.dp(ctx,18), Ui.dp(ctx,14), Ui.dp(ctx,18), Ui.dp(ctx,6));
        root.addView(title);

        statusArea = new LinearLayout(ctx);
        statusArea.setOrientation(LinearLayout.VERTICAL);
        root.addView(statusArea);
    }

    @Override
    public View getView() { return root; }

    public void onResume() { }
}