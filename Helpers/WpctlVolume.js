.pragma library

function command(deviceId, defaultTarget, volume) {
  const target = deviceId < 0 ? defaultTarget : String(deviceId);
  const percent = Math.round(volume * 10000) / 100 + "%";
  return ["sh", "-c", 'wpctl set-mute "$1" 0 && wpctl set-volume "$1" "$2"', "sh", target, percent];
}
