package org.koshernews;

import android.content.res.Configuration;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;

import org.kivy.android.PythonActivity;
import org.libsdl.app.SDLActivity;

/**
 * The app's screen: Kivy's usual one, with the phone's Back key passed to the app as Escape,
 * and the direction pad and OK as arrow keys and Enter.
 *
 * Some keypad phones report their keypad as a game controller (it has a
 * D-pad), so SDL turns these keys into controller buttons that the app never sees, and they did
 * nothing. Catching them here, before SDL, makes them work on every phone (main.py, on_key_down).
 */
public class NewsActivity extends PythonActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // On keypad phones the system navigation bar wastes space: the physical keys do the same thing
        if (getResources().getConfiguration().keyboard == Configuration.KEYBOARD_12KEY) {
            getWindow().getDecorView().setSystemUiVisibility(
                getWindow().getDecorView().getSystemUiVisibility()
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    /** The key the app gets for this one, or 0 to leave it to SDL. */
    private static int keyForApp(int key) {
        switch (key) {
            case KeyEvent.KEYCODE_BACK:
                return KeyEvent.KEYCODE_ESCAPE;
            case KeyEvent.KEYCODE_DPAD_CENTER:
                return KeyEvent.KEYCODE_ENTER;
            case KeyEvent.KEYCODE_DPAD_UP:
            case KeyEvent.KEYCODE_DPAD_DOWN:
            case KeyEvent.KEYCODE_DPAD_LEFT:
            case KeyEvent.KEYCODE_DPAD_RIGHT:
                return key;
            default:
                return 0;
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int key = keyForApp(event.getKeyCode());
        if (key != 0) {
            try {
                if (event.getAction() == KeyEvent.ACTION_DOWN) {
                    // Held down: only the arrows repeat
                    boolean arrow = key != KeyEvent.KEYCODE_ESCAPE && key != KeyEvent.KEYCODE_ENTER;
                    if (event.getRepeatCount() == 0 || arrow) {
                        SDLActivity.onNativeKeyDown(key);
                    }
                } else if (event.getAction() == KeyEvent.ACTION_UP) {
                    SDLActivity.onNativeKeyUp(key);
                }
                return true;
            } catch (Throwable e) {
                // The app hasn't started yet: the key works as usual
            }
        }
        return super.dispatchKeyEvent(event);
    }
}
