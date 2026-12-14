"""Private session bus command for the event regressions."""

from xml.sax.saxutils import escape


def private_session(runtime, command, *, activate=False):
    config = runtime / "bus.conf"
    services = "<standard_session_servicedirs/>" if activate else ""
    config.write_text(f"""<busconfig>
  <type>session</type><auth>EXTERNAL</auth>
  <listen>unix:path={escape(str(runtime / 'bus'))}</listen>
  {services}
  <policy context="default">
    <allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/>
  </policy>
</busconfig>
""")
    return ["dbus-run-session", f"--config-file={config}", "--", *command]
