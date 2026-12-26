#!/usr/bin/env -S bash

# Ensure at least one argument is provided.
if [ "$#" -lt 1 ]; then
    # Print usage information to standard error.
    echo "Error: No application specified." >&2
    echo "Usage: $0 {kitty|ghostty|foot|alacritty|wezterm|starship|fuzzel|walker|pywalfox|cava|yazi|labwc|niri|hyprland|sway|scroll|mango|btop|zathura} [dark|light]" >&2
    exit 1
fi

APP_NAME="$1"
MODE="${2:-}" # Optional second argument for dark/light mode

# Resolve from this script, not the caller's working directory.
apply_toml_theme() {
    local script_path script_dir
    script_path=$(readlink -f -- "${BASH_SOURCE[0]}") || return
    script_dir=$(dirname -- "$script_path") || return
    python3 "$script_dir/../python/src/theming/apply-toml-theme.py" "$@"
}

# Whether a mango config includes this exact theme file, however the path is written.
mango_sources_theme() {
    local config=$1 theme=$2 line path
    [ -f "$config" ] || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        [[ $line =~ ^[[:space:]]*source(-optional)?[[:space:]]*=[[:space:]]*(.*[^[:space:]])[[:space:]]*$ ]] || continue
        path=${BASH_REMATCH[2]}
        case $path in
        "~/"*) path=$HOME/${path#"~/"} ;;
        /*) ;;
        *) path=$(dirname "$config")/${path#./} ;;
        esac
        if [ "$path" = "$theme" ] || [ "$path" -ef "$theme" ]; then
            return 0
        fi
    done <"$config"
    return 1
}

# Any step that fails is the result of this script, also when later ones succeed.
FAILED=0
trap 'FAILED=$?' ERR

# excused CODE CHECK...: a step that failed with CODE is fine if CHECK succeeds.
# A command that doesn't exist never is.
excused() {
    local code=$1
    shift
    [ "$code" -ne 127 ] && "$@" >/dev/null 2>&1 && return 0
    return "$code"
}

# A program that isn't running reads the new theme when it starts, so a reload that
# doesn't reach it is excused by "stopped" and a check that finds it running.
stopped() {
    ! "$@"
}

# Whether one of these is the socket of a running compositor.
has_socket() {
    local socket
    for socket in "$@"; do
        [ -S "$socket" ] && return 0
    done
    return 1
}

# --- Apply theme based on the application name ---
case "$APP_NAME" in
kitty)
    # Many configs use: include ./current-theme.conf
    # Point it at the generated theme whenever the hook runs (including when noctalia.conf
    # was unchanged on disk and the hook was forced from the template processor).
    NOCTALIA_THEME="$HOME/.config/kitty/themes/noctalia.conf"
    CURRENT_THEME="$HOME/.config/kitty/current-theme.conf"
    if [ -f "$NOCTALIA_THEME" ]; then
        mkdir -p "$HOME/.config/kitty"
        ln -sf "themes/noctalia.conf" "$CURRENT_THEME"
    fi
    KITTY_CONF="$HOME/.config/kitty/kitty.conf"
    if [ -w "$KITTY_CONF" ]; then
        # It downloads kitty's own themes first, so it fails offline. The include it adds is enough.
        kitty +kitten themes --reload-in=all noctalia ||
            excused $? grep -qE '^\s*include\s+(\./)?current-theme\.conf' "$KITTY_CONF"
    else
        kitty +runpy "from kitty.utils import *; reload_conf_in_all_kitties()"
    fi
    # Trigger kitty's live config reload after the template has been regenerated.
    pkill -USR1 kitty >/dev/null 2>&1 || true
    ;;

ghostty)
    # Check both potential config files
    CONFIG_FILES=("$HOME/.config/ghostty/config" "$HOME/.config/ghostty/config.ghostty")
    FOUND_CONFIG=false

    for CONFIG_FILE in "${CONFIG_FILES[@]}"; do
        if [ -f "$CONFIG_FILE" ]; then
            FOUND_CONFIG=true
            # Check if theme is already set to noctalia (flexible spacing)
            if grep -qE "^theme\s*=\s*noctalia$" "$CONFIG_FILE"; then
                : # Already correct
            elif grep -qE "^theme\s*=" "$CONFIG_FILE"; then
                # Replace existing theme line in-place
                sed -i -E 's/^theme\s*=.*/theme = noctalia/' "$CONFIG_FILE"
            else
                # Ensure file ends with newline, then append the theme line
                sed -i -e '$a\' "$CONFIG_FILE"
                echo "theme = noctalia" >>"$CONFIG_FILE"
            fi
        fi
    done

    if [ "$FOUND_CONFIG" = true ]; then
        # Only signal if ghostty is running
        pgrep -f ghostty >/dev/null && pkill -SIGUSR2 ghostty || true
    else
        echo "Error: No ghostty config file found at ${CONFIG_FILES[*]}" >&2
        exit 1
    fi
    ;;

foot)
    CONFIG_FILE="$HOME/.config/foot/foot.ini"

    # Check if the config file exists, create it if it doesn't.
    if [ ! -f "$CONFIG_FILE" ]; then
        # Create the config directory if it doesn't exist
        mkdir -p "$(dirname "$CONFIG_FILE")"
        # Create the config file with the noctalia theme
        cat >"$CONFIG_FILE" <<'EOF'
[main]
include=~/.config/foot/themes/noctalia
EOF
    else
        # Check if theme is already set to noctalia
        if ! grep -q "include.*noctalia" "$CONFIG_FILE"; then
            # Remove any existing theme include line to prevent duplicates.
            sed -i '/include=.*themes/d' "$CONFIG_FILE"
            if grep -q '^\[main\]' "$CONFIG_FILE"; then
                # Insert the include line after the existing [main] section header
                sed -i '/^\[main\]/a include=~/.config/foot/themes/noctalia' "$CONFIG_FILE"
            else
                # If [main] doesn't exist, create it at the beginning with the include
                sed -i '1i [main]\ninclude=~/.config/foot/themes/noctalia\n' "$CONFIG_FILE"
            fi
        fi
    fi
    ;;

alacritty)
    CONFIG_FILE="$HOME/.config/alacritty/alacritty.toml"
    NEW_THEME_PATH='~/.config/alacritty/themes/noctalia.toml'

    apply_toml_theme alacritty "$CONFIG_FILE" --theme-path "$NEW_THEME_PATH" || exit $?
    ;;

wezterm)
    CONFIG_FILE="$HOME/.config/wezterm/wezterm.lua"
    WEZTERM_SCHEME_LINE='config.color_scheme = "Noctalia"'

    # Check if the config file exists.
    if [ -f "$CONFIG_FILE" ]; then

        # Check if theme is already set to Noctalia (matches 'Noctalia' or "Noctalia")
        if ! grep -q "^\s*config\.color_scheme\s*=\s*['\"]Noctalia['\"]\s*" "$CONFIG_FILE"; then
            # Not set to Noctalia. Check if *any* color_scheme line exists.
            if grep -q '^\s*config\.color_scheme\s*=' "$CONFIG_FILE"; then
                # It exists, so we replace it with our desired line.
                sed -i "s|^\(\s*config\.color_scheme\s*=\s*\).*$|\1\"Noctalia\"|" "$CONFIG_FILE"
            else
                # It doesn't exist, so we add it before the 'return config' line.
                if grep -q '^\s*return\s*config' "$CONFIG_FILE"; then
                    # 'return config' exists. Insert the line before it.
                    sed -i '/^\s*return\s*config/i\'"$WEZTERM_SCHEME_LINE" "$CONFIG_FILE"
                else
                    # This is a problem. We can't find the insertion point.
                    echo "Warning: 'config.color_scheme' not set and 'return config' line not found." >&2
                    echo "         Make sure $CONFIG_FILE is correct: https://wezterm.org/config/files.html" >&2
                fi
            fi
        fi
        # touching the config file fools wezterm into reloading it
        touch "$CONFIG_FILE"
    else
        echo "Error: wezterm.lua not found at $CONFIG_FILE" >&2
        echo "Instructions to create it: https://wezterm.org/config/files.html" >&2
        exit 1
    fi
    ;;

fuzzel)
    CONFIG_FILE="$HOME/.config/fuzzel/fuzzel.ini"

    # Check if the config file exists, create it if it doesn't.
    if [ ! -f "$CONFIG_FILE" ]; then
        # Create the config directory if it doesn't exist
        mkdir -p "$(dirname "$CONFIG_FILE")"
        # Create the config file with the noctalia theme
        cat >"$CONFIG_FILE" <<'EOF'
include=~/.config/fuzzel/themes/noctalia
EOF
    else
        # Check if theme is already set to noctalia
        if grep -q "^include=~/.config/fuzzel/themes/noctalia$" "$CONFIG_FILE"; then
            : # Already correct
        elif grep -q "^include=.*themes" "$CONFIG_FILE"; then
            # Replace existing theme include line in-place
            sed -i 's|^include=.*themes.*|include=~/.config/fuzzel/themes/noctalia|' "$CONFIG_FILE"
        else
            # Add the new theme include line
            echo "include=~/.config/fuzzel/themes/noctalia" >>"$CONFIG_FILE"
        fi
    fi
    ;;

walker)
    CONFIG_FILE="$HOME/.config/walker/config.toml"
    apply_toml_theme walker "$CONFIG_FILE" || exit $?
    ;;

vicinae)
    # Apply the theme
    vicinae theme set noctalia || excused $? stopped vicinae ping
    ;;

pywalfox)
    # Set dark/light mode first if MODE is specified
    if [ -n "$MODE" ]; then
        if [ "$MODE" = "dark" ] || [ "$MODE" = "light" ]; then
            pywalfox "$MODE"
        else
            echo "Warning: Invalid mode '$MODE'. Expected 'dark' or 'light'. Skipping mode switch." >&2
        fi
    fi
    # Update the theme
    pywalfox update
    ;;

cava)
    CONFIG_FILE="$HOME/.config/cava/config"
    THEME_MODIFIED=false

    # Check if the config file exists.
    if [ -f "$CONFIG_FILE" ]; then
        # Check if [color] section exists
        if grep -q '^\[color\]' "$CONFIG_FILE"; then
            # Check if theme is already set to noctalia under [color] (flexible spacing)
            if sed -n '/^\[color\]/,/^\[/p' "$CONFIG_FILE" | grep -qE '^theme\s*=\s*"noctalia"'; then
                : # Already correct
            elif sed -n '/^\[color\]/,/^\[/p' "$CONFIG_FILE" | grep -qE '^theme\s*='; then
                # Replace existing theme line under [color]
                sed -i -E '/^\[color\]/,/^\[/{s/^theme\s*=.*/theme = "noctalia"/}' "$CONFIG_FILE"
                THEME_MODIFIED=true
            else
                # Add theme line after [color]
                sed -i '/^\[color\]/a theme = "noctalia"' "$CONFIG_FILE"
                THEME_MODIFIED=true
            fi
        else
            # Add [color] section with theme at the end of file
            echo "" >>"$CONFIG_FILE"
            echo "[color]" >>"$CONFIG_FILE"
            echo 'theme = "noctalia"' >>"$CONFIG_FILE"
            THEME_MODIFIED=true
        fi

        # Reload cava if it's running, but only if it's not using stdin config (standalone cava).
        # Not by command line: that would find this script.
        if ! pgrep -u "$UID" -a cava | grep -q -- "-p.*stdin"; then
            pkill -USR1 -u "$UID" cava || excused $? stopped pgrep -u "$UID" cava
        fi
    else
        echo "Error: cava config file not found at $CONFIG_FILE" >&2
        exit 1
    fi
    ;;

yazi)
    CONFIG_FILE="$HOME/.config/yazi/theme.toml"
    apply_toml_theme yazi "$CONFIG_FILE" || exit $?
    ;;

labwc)
    # Update the theme
    labwc -r || excused $? stopped kill -0 "$LABWC_PID"
    ;;

niri)
    CONFIG_FILE="$HOME/.config/niri/config.kdl"
    INCLUDE_LINE='include "./noctalia.kdl"'

    # Check if the config file exists.
    if [ ! -f "$CONFIG_FILE" ]; then
        mkdir -p "$(dirname "$CONFIG_FILE")"
        echo -e "\n$INCLUDE_LINE\n" >"$CONFIG_FILE"
    else
        # Check if noctalia include already exists (flexible: quotes, ./ prefix)
        if grep -qE 'include\s+["'"'"'](\./)?noctalia\.kdl["'"'"']' "$CONFIG_FILE"; then
            : # Already included
        else
            # Add the include line to the end of the file
            echo -e "\n$INCLUDE_LINE\n" >>"$CONFIG_FILE"
        fi
    fi
    ;;

hyprland)
    echo "🎨 Applying 'noctalia' theme to Hyprland..."
    source "$(dirname "$(readlink -f "$0")")/hypr-config-resolve.sh"
    hypr_config_resolve || exit 1
    CONFIG_DIR=$HYPR_CONFIG_DIR
    CONF_CONFIG_FILE=$HYPR_CONFIG_FILE
    LUA_CONFIG_FILE=$HYPR_CONFIG_FILE
    mkdir -p "$CONFIG_DIR"

    CONF_THEME_FILE="$CONFIG_DIR/noctalia/noctalia-colors.conf"
    LUA_THEME_FILE="$CONFIG_DIR/noctalia/noctalia-colors.lua"

    CONF_INCLUDE_LINE="source = $CONF_THEME_FILE"
    LUA_THEME_ESCAPED=${LUA_THEME_FILE//\\/\\\\}
    LUA_THEME_ESCAPED=${LUA_THEME_ESCAPED//\"/\\\"}
    LUA_INCLUDE_LINE="dofile(\"$LUA_THEME_ESCAPED\")"

    if [ "$HYPR_CONFIG_LANGUAGE" = lua ]; then
      if grep -qF 'noctalia-colors.lua' "$LUA_CONFIG_FILE"; then
        echo "Lua theme already included, skipping modification."
      else
        if [ -L "$LUA_CONFIG_FILE" ] && [ ! -w "$LUA_CONFIG_FILE" ]; then
          echo "Detected read-only symlink, converting to local file..."
          cp --remove-destination "$(readlink -f "$LUA_CONFIG_FILE")" "$LUA_CONFIG_FILE"
          chmod +w "$LUA_CONFIG_FILE"
        fi

        printf "\n%s\n%s\n" \
          "-- This loads Noctalia-generated Hyprland colors." \
          "$LUA_INCLUDE_LINE" >> "$LUA_CONFIG_FILE"

        echo "Added Noctalia Lua theme include to config."
      fi

    else
      # Existing hyprlang behavior preserved for legacy users.
      if [ ! -f "$CONF_CONFIG_FILE" ]; then
        echo "Config file not found, creating $CONF_CONFIG_FILE..."
        mkdir -p "$(dirname "$CONF_CONFIG_FILE")"
        printf "\n%s\n" "$CONF_INCLUDE_LINE" > "$CONF_CONFIG_FILE"
        echo "Created new config file with noctalia theme."
      else
        if grep -qE 'source\s*=\s*.*noctalia.*\.conf' "$CONF_CONFIG_FILE"; then
          echo "Theme already included, skipping modification."
        else
          if [ -L "$CONF_CONFIG_FILE" ] && [ ! -w "$CONF_CONFIG_FILE" ]; then
            echo "Detected read-only symlink, converting to local file..."
            cp --remove-destination "$(readlink -f "$CONF_CONFIG_FILE")" "$CONF_CONFIG_FILE"
            chmod +w "$CONF_CONFIG_FILE"
          fi

          printf "\n%s\n" "$CONF_INCLUDE_LINE" >> "$CONF_CONFIG_FILE"
          echo "Added noctalia theme include to config."
        fi
      fi
    fi

    # Reload hyprland
    hyprctl reload || excused $? stopped has_socket "${XDG_RUNTIME_DIR:-/run/user/$UID}/hypr/$HYPRLAND_INSTANCE_SIGNATURE/.socket.sock"
    ;;

sway)
    echo "🎨 Applying 'noctalia' theme to Sway..."
    CONFIG_DIR="$HOME/.config/sway"
    CONFIG_FILE="$CONFIG_DIR/config"
    INCLUDE_LINE='include ~/.config/sway/noctalia'

    # Check if the config file exists.
    if [ ! -f "$CONFIG_FILE" ]; then
        echo "Config file not found, creating $CONFIG_FILE..."
        mkdir -p "$(dirname "$CONFIG_FILE")"
        echo -e "\n$INCLUDE_LINE\n" >"$CONFIG_FILE"
        echo "Created new config file with noctalia theme."
    else
        # Check if noctalia include already exists (flexible matching)
        if grep -qE 'include\s+.*noctalia' "$CONFIG_FILE"; then
            echo "Theme already included, skipping modification."
        else
            # Only convert symlink when we actually need to write (NixOS read-only symlinks)
            if [ -L "$CONFIG_FILE" ] && [ ! -w "$CONFIG_FILE" ]; then
                echo "Detected read-only symlink, converting to local file..."
                cp --remove-destination "$(readlink -f "$CONFIG_FILE")" "$CONFIG_FILE"
                chmod +w "$CONFIG_FILE"
            fi
            # Add the include line to the end of the file
            echo -e "\n$INCLUDE_LINE\n" >>"$CONFIG_FILE"
            echo "✅ Added noctalia theme include to config."
        fi
    fi

    # Reload sway
    swaymsg reload || excused $? stopped has_socket "$SWAYSOCK"
    ;;

scroll)
    echo "Applying 'noctalia' theme to Scroll..."
    CONFIG_DIR="$HOME/.config/scroll"
    CONFIG_FILE="$CONFIG_DIR/config"
    INCLUDE_LINE='include ~/.config/scroll/noctalia'

    # Check if the config file exists.
    if [ ! -f "$CONFIG_FILE" ]; then
        echo "Config file not found, creating $CONFIG_FILE..."
        mkdir -p "$(dirname "$CONFIG_FILE")"
        echo -e "\n$INCLUDE_LINE\n" >"$CONFIG_FILE"
        echo "Created new config file with noctalia theme."
    else
        # Check if noctalia include already exists (flexible matching)
        if grep -qE 'include\s+.*noctalia' "$CONFIG_FILE"; then
            echo "Theme already included, skipping modification."
        else
            # Only convert symlink when we actually need to write
            if [ -L "$CONFIG_FILE" ] && [ ! -w "$CONFIG_FILE" ]; then
                echo "Detected read-only symlink, converting to local file..."
                cp --remove-destination "$(readlink -f "$CONFIG_FILE")" "$CONFIG_FILE"
                chmod +w "$CONFIG_FILE"
            fi
            # Add the include line to the end of the file
            echo -e "\n$INCLUDE_LINE\n" >>"$CONFIG_FILE"
            echo "Added noctalia theme include to config."
        fi
    fi

    # Reload scroll
    scrollmsg reload || excused $? stopped has_socket "$SCROLLSOCK" "$SWAYSOCK"
    ;;

mango)
    CONFIG_DIR="$HOME/.config/mango"
    MAIN_CONFIG="$CONFIG_DIR/config.conf"
    THEME_FILE="$CONFIG_DIR/noctalia.conf"
    BACKUP_FILE="$CONFIG_DIR/theme.conf.bak"
    # This sources the noctalia theme file (use ~ for portability)
    SOURCE_LINE="source = ~${THEME_FILE#$HOME}"

    # Color variables that should be moved to theme file
    COLOR_VARS="shadowscolor|rootcolor|bordercolor|focuscolor|maximizescreencolor|urgentcolor|scratchpadcolor|globalcolor|overlaycolor"

    # Create config directory if it doesn't exist
    mkdir -p "$CONFIG_DIR"

    if mango_sources_theme "$MAIN_CONFIG" "$THEME_FILE"; then
        : # Theme already set
    else
        # First-time setup: backup and remove legacy color definitions, unless the
        # user already splits the config into files under home. Those stay as they
        # are; the theme goes last, so its colors apply.
        conf_files=("$CONFIG_DIR"/*.conf)
        if [ -f "$MAIN_CONFIG" ] && grep -qE "^source\s*=\s*(~|$HOME)" "$MAIN_CONFIG"; then
            conf_files=()
        fi

        # Scan all .conf files in config directory for legacy color variables
        for conf_file in "${conf_files[@]}"; do
            # Skip if no .conf files exist or if it's the theme file itself
            [ -e "$conf_file" ] || continue
            [ "$conf_file" = "$THEME_FILE" ] && continue

            # Check if this file contains any color variable definitions
            if grep -qE "^($COLOR_VARS)\s*=" "$conf_file"; then
                # Extract and append color definitions to backup file
                grep -E "^($COLOR_VARS)\s*=" "$conf_file" >>"$BACKUP_FILE"

                # Remove color definitions from original file
                if [ -L "$conf_file" ] && [ ! -w "$conf_file" ]; then
                    # Read-only symlink (e.g. NixOS): convert to local file
                    cp --remove-destination "$(readlink -f "$conf_file")" "$conf_file"
                    chmod +w "$conf_file"
                    sed -i -E "/^($COLOR_VARS)\s*=/d" "$conf_file"
                else
                    # Edit the real file, preserving any writable symlink
                    sed -i -E "/^($COLOR_VARS)\s*=/d" "$(readlink -f "$conf_file")"
                fi
            fi
        done

        # Only convert symlink when we actually need to write
        if [ -L "$MAIN_CONFIG" ] && [ ! -w "$MAIN_CONFIG" ]; then
            echo "Detected read-only symlink, converting to local file..."
            cp --remove-destination "$(readlink -f "$MAIN_CONFIG")" "$MAIN_CONFIG"
            chmod +w "$MAIN_CONFIG"
        fi

        # Add source line to main config
        if [ -f "$MAIN_CONFIG" ]; then
            echo "" >>"$MAIN_CONFIG"
            echo "# This sources the noctalia theme" >>"$MAIN_CONFIG"
            echo -e "\n$SOURCE_LINE\n" >>"$MAIN_CONFIG"
        else
            echo "# This sources the noctalia theme" >"$MAIN_CONFIG"
            echo -e "\n$SOURCE_LINE\n" >>"$MAIN_CONFIG"
        fi
    fi

    # Trigger live reload
    # NixOS runs mango under a wrapped name.
    mmsg -s -d reload_config || excused $? stopped pgrep -u "$UID" -x '\.?mango(-wrapped)?'
    ;;

btop)
    CONFIG_FILE="$HOME/.config/btop/btop.conf"

    if [ -f "$CONFIG_FILE" ]; then
        # Check if theme is already set to noctalia (flexible spacing)
        if grep -qE '^color_theme\s*=\s*"noctalia"' "$CONFIG_FILE"; then
            : # Already correct
        elif grep -qE '^color_theme\s*=' "$CONFIG_FILE"; then
            # Replace existing color_theme line in-place
            sed -i -E 's/^color_theme\s*=.*/color_theme = "noctalia"/' "$CONFIG_FILE"
        else
            sed -i -e '$a\' "$CONFIG_FILE"
            echo 'color_theme = "noctalia"' >>"$CONFIG_FILE"
        fi

        pkill -SIGUSR2 -u "$UID" -x btop || excused $? stopped pgrep -u "$UID" -x btop
    else
        echo "Warning: btop config file not found at $CONFIG_FILE" >&2
    fi
    ;;

zathura)
    # This fails without a session bus, and then no zathura can be reached either.
    BUS_NAMES=$(dbus-send --session \
        --dest=org.freedesktop.DBus \
        --type=method_call \
        --print-reply \
        /org/freedesktop/DBus \
        org.freedesktop.DBus.ListNames) || excused $? true

    for id in $(grep -o 'org.pwmt.zathura.PID-[0-9]*' <<<"$BUS_NAMES"); do
        dbus-send --session \
            --dest="$id" \
            --type=method_call \
            /org/pwmt/zathura \
            org.pwmt.zathura.ExecuteCommand \
            string:"source"
    done
    ;;

starship)
    PALETTE_FILE="$HOME/.cache/noctalia/starship-palette.toml"

    # Respect STARSHIP_CONFIG env var, then fall back to standard lookup order.
    if [ -n "$STARSHIP_CONFIG" ]; then
        CONFIG_FILE="$STARSHIP_CONFIG"
    elif [ -f "$HOME/.config/starship.toml" ]; then
        CONFIG_FILE="$HOME/.config/starship.toml"
    elif [ -f "$HOME/.config/starship/starship.toml" ]; then
        CONFIG_FILE="$HOME/.config/starship/starship.toml"
    else
        CONFIG_FILE="$HOME/.config/starship.toml"
    fi
    apply_toml_theme starship --palette-file "$PALETTE_FILE" -- "$CONFIG_FILE" || exit $?
    ;;

*)
    # Handle unknown application names.
    echo "Error: Unknown application '$APP_NAME'." >&2
    exit 1
    ;;
esac

exit "$FAILED"
