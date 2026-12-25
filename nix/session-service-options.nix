# How systemd runs the shell, for the units that the Home Manager and NixOS
# modules generate. Matches the packaged Scripts/systemd/atmosphera.service:
# the session profile is published before anything ordered after the unit's
# start, such as the distribution's own fcitx autostart, can run.
{ lib, package }:
{
  Type = "exec";
  # "-": without a profile the shell still starts, and publishes its own.
  ExecStartPre = "-${package}/libexec/atmosphera-publish-profile";
  ExecStart = lib.getExe package;
  Restart = "on-failure";
}
