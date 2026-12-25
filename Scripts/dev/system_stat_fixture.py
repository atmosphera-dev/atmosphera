"""SystemStatService and HardwareHealthService over controlled sensor files."""
from service_fixture import ROOT, service_fixture, singleton


THRESHOLDS = ('cpu', 'temp', 'gpu', 'mem', 'swap', 'disk', 'diskAvail')
SETTINGS = '''property string cacheDir: Quickshell.env("WORK") + "/cache/"
property QtObject data: QtObject {
  property QtObject hardwareHealth: QtObject {
    property bool thermalWarnings: true
    property int warnOffsetC: 10
    property int sustainedPolls: 2
    property bool enableHistoryLog: false
    property bool uncleanShutdownNotice: false
  }
  property QtObject systemMonitor: QtObject {
    property bool enableDgpuMonitoring: false
    property bool useCustomColors: false
    property color warningColor: "yellow"
    property color criticalColor: "red"
''' + ''.join(f'    property int {name}{level}Threshold: {value}\n'
              for name in THRESHOLDS for level, value in (('Warning', 80), ('Critical', 90))) + '''
  }
}'''


def system_stats(test):
    context = service_fixture('system-stats')
    fixture = context.__enter__()
    test.addCleanup(context.__exit__, None, None, None)
    for name in ('DiskUsageSampler', 'SystemStatDemand'):
        if (ROOT / f'Services/System/{name}.qml').exists():
            fixture.copy(f'Services/System/{name}.qml')
    fixture.copy('Services/System/SystemStatService.qml', 'Services/Hardware/HardwareHealthService.qml',
                 'Scripts/python/src/hardware/thermal-history-logger.py')
    fixture.write('Commons/Settings.qml', singleton(SETTINGS, 'import QtQuick\nimport Quickshell'))
    fixture.write('Commons/Time.qml', singleton('signal resumed'))
    fixture.write('Commons/AtmoColor.qml', singleton(
        'property color mPrimary: "blue"\nproperty color mTertiary: "yellow"\nproperty color mError: "red"'))
    # The real observation over controlled evidence of a lock. Older trees have none.
    if (ROOT / 'Services/Locker/LockObservationService.qml').exists():
        fixture.copy('Services/Locker/LockObservationService.qml')
    fixture.write('Services/Locker/LockOwnerService.qml', singleton('property bool secure: false\nproperty string state: "unlocked"'))
    fixture.write('Services/Locker/LockerService.qml', singleton(
        'property string observedSession: "3"\nproperty bool observedSessionEnded: false\nproperty var lockedHint: false\n'
        'property var lockedHintSample: ({locked: false, witnessed: false})'))
    fixture.write('Services/Compositor/NiriIpcStatus.qml', singleton('property bool isNiriSession: true'))
    fixture.write('Services/UI/PanelService.qml', singleton('property var lockScreen: null'))
    fixture.write('Services/UI/ToastService.qml', singleton('''property var warnings: []
        function showWarning(title, text, duration, action, callback) {
          warnings = warnings.concat([{"title": title, "callback": callback}]);
        }'''))
    fixture.write('Services/Hardware/BatteryService.qml', singleton(
        'property bool batteryReady: false\nproperty real batteryPercentage: 0\nproperty bool batteryPluggedIn: false'))
    return fixture


def sensor_file(fixture, name, value):
    """Replace the file in one step, so a poll never reads half a value."""
    path = fixture.work / 'sensors' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + '.new')
    staged.write_text(f'{value}\n')
    staged.replace(path)
    return path
