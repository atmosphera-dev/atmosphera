pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/LocationData.js" as Data
import "../../Helpers/LocationRetry.js" as Retry
import qs.Commons

// Location and weather service with decoupled geocoding and weather fetching.
Singleton {
  id: root

  property string locationFile: Quickshell.env("ATMOSPHERA_WEATHER_FILE") || (Settings.cacheDir + "location.json")
  property int weatherUpdateFrequency: 30 * 60

  // The place last looked up, with its forecast. Always replaced as a whole.
  property var _place: null
  property bool _cacheRead: false
  // The request in flight. Only its own answer is used.
  property var _request: null
  // An update came while an address was being looked up
  property bool _updateHeld: false
  readonly property bool busy: _request !== null
  property var _geocodeRetry: Retry.initial()

  // Settings promises no weather requests while weather is off. A dark mode
  // schedule calculates sunrise and sunset by itself then.
  readonly property bool _forecastWanted: Settings.data.location.weatherEnabled
  readonly property string _locationWanted: JSON.stringify([Settings.data.location.name, Settings.data.location.autoLocate])

  // No place is wanted. The name is also empty while the settings are read, which
  // clears nothing, and while an address is looked up.
  readonly property bool _cleared: Settings.isLoaded && !Settings.data.location.name && !Settings.data.location.autoLocate
  // Set when the saved place was cleared before its file was read
  property bool _dropCache: false

  on_ClearedChanged: {
    if (_cleared)
      forget();
  }

  on_LocationWantedChanged: {
    retireRequest();
    _geocodeRetry = Retry.initial();
    publish();
    Qt.callLater(update);
  }

  on_ForecastWantedChanged: {
    if (_forecastWanted)
      Qt.callLater(update);
    else if (_request?.kind === "forecast")
      retireRequest();
  }

  Component.onDestruction: retireRequest()

  // Talia weather
  readonly property int taliaMascotWeatherMonth: 3
  readonly property int taliaMascotWeatherDay: 1

  readonly property bool taliaWeatherMascotDayActive: {
    const d = Time.now;
    return d.getMonth() === root.taliaMascotWeatherMonth && d.getDate() === root.taliaMascotWeatherDay;
  }

  readonly property bool taliaWeatherMascotActive: taliaWeatherMascotDayActive || Settings.data.location.weatherTaliaMascotAlways

  readonly property alias data: shown

  // True when the user has set a location name or enabled auto-locate
  readonly property bool locationConfigured: Settings.data.location.name !== "" || Settings.data.location.autoLocate

  // True while the coordinates below belong to the configured location
  property bool coordinatesReady: false
  property string stableLatitude: ""
  property string stableLongitude: ""
  property string stableName: ""

  // What is known about the configured location, empty while it is being looked up
  QtObject {
    id: shown
    property string latitude: ""
    property string longitude: ""
    property string name: ""
    property int weatherLastFetch: 0
    property var weather: null
  }

  FileView {
    id: locationFileView
    path: locationFile
    printErrors: false
    onAdapterUpdated: saveTimer.start()
    onLoaded: {
      Logger.d("Location", "Loaded cached data");
      root.cacheSettled(Data.cachedPlace(cache));
    }
    onLoadFailed: root.cacheSettled(null)

    JsonAdapter {
      id: cache
      property string latitude: ""
      property string longitude: ""
      property string name: ""
      property int weatherLastFetch: 0
      property var weather: null
    }
  }

  // Formatted coordinates for UI display
  readonly property string displayCoordinates: {
    if (!root.coordinatesReady || root.stableLatitude === "" || root.stableLongitude === "") {
      return "";
    }
    const lat = parseFloat(root.stableLatitude).toFixed(4);
    const lon = parseFloat(root.stableLongitude).toFixed(4);
    return `${lat}, ${lon}`;
  }

  // Auto-geolocate timer - periodically updates location via IP geolocation
  Timer {
    id: autoLocateTimer
    interval: 30 * 60 * 1000
    running: Settings.data.location.autoLocate
    repeat: true
    triggeredOnStart: true
    onTriggered: root.geolocateAndApply()
  }

  Timer {
    id: updateTimer
    interval: 20 * 1000
    running: root._forecastWanted || Settings.data.colorSchemes.schedulingMode === "location"
    repeat: true
    onTriggered: {
      update();
    }
  }

  // A connection that dies silently would otherwise block every later request.
  Timer {
    id: requestDeadline
    interval: 30 * 1000
    onTriggered: root.finishRequest(root._request, null)
  }

  Timer {
    id: saveTimer
    running: false
    interval: 1000
    onTriggered: locationFileView.writeAdapter()
  }

  function init() {
    Logger.i("Location", "Service started");
  }

  function cacheSettled(place) {
    _cacheRead = true;
    if (_cleared || _dropCache) {
      _dropCache = false;
      // Keep an answer that has already replaced what was cleared.
      if (_place)
        save(_place);
      else
        forget();
      update();
      return;
    }
    // An answer that arrived first is newer than the cache.
    if (!_place) {
      _place = place;
      publish();
    }
    update();
  }

  function accept(place) {
    _place = place;
    publish();
    save(place);
  }

  // Nothing of a place whose name was cleared is kept, here or on disk
  function forget() {
    _dropCache = !_cacheRead;
    _place = null;
    publish();
    root.stableLatitude = "";
    root.stableLongitude = "";
    root.stableName = "";
    // A lock screen can run with other settings than the shell that shares this file.
    if (!Settings.readOnly)
      save(null);
  }

  function save(place) {
    cache.name = place?.name ?? "";
    cache.latitude = place?.latitude ?? "";
    cache.longitude = place?.longitude ?? "";
    cache.weather = place?.weather ?? null;
    cache.weatherLastFetch = place?.fetchedAt ?? 0;
  }

  function placeKnown() {
    return _place !== null && _place.name === Settings.data.location.name;
  }

  // Shows the known place while it is the configured one, so nothing is ever shown
  // under another name and going back to that place needs no request. Readiness
  // changes last on the way up and first on the way down.
  function publish() {
    const place = placeKnown() ? _place : null;
    if (!place)
      root.coordinatesReady = false;

    shown.name = place?.name ?? "";
    shown.latitude = place?.latitude ?? "";
    shown.longitude = place?.longitude ?? "";
    shown.weatherLastFetch = place?.fetchedAt ?? 0;
    const weather = place?.weather ?? null;
    if (shown.weather !== weather)
      shown.weather = weather;

    if (place) {
      root.stableLatitude = place.latitude;
      root.stableLongitude = place.longitude;
      root.stableName = place.label;
      root.coordinatesReady = true;
    }
  }

  // Looks up the configured location, then its forecast if something needs it
  function update() {
    if (_request?.kind === "address")
      _updateHeld = true;
    if (!_cacheRead || busy)
      return;
    if (!placeKnown())
      geocode(Settings.data.location.name);
    else if (_forecastWanted && Data.forecastDue(_place, Time.timestamp, weatherUpdateFrequency))
      fetchForecast(_place);
  }

  // Sends a request in place of the one in flight. `read` turns the reply into a
  // place, or null when it is unusable. `done` gets that place and the HTTP status.
  function sendRequest(kind, url, read, done) {
    retireRequest();
    const request = {
      kind: kind,
      read: read,
      done: done,
      xhr: new XMLHttpRequest()
    };
    _request = request;
    requestDeadline.restart();
    Logger.d("Location", "Requesting", kind);
    request.xhr.onreadystatechange = function () {
      if (request.xhr.readyState === XMLHttpRequest.DONE)
        root.finishRequest(request, request.xhr);
    };
    request.xhr.open("GET", url);
    request.xhr.send();
  }

  function retireRequest() {
    const request = _request;
    // Aborting reports the request as done, which must find it retired.
    _request = null;
    requestDeadline.stop();
    request?.xhr.abort();
  }

  // Without a response the request ran out of time.
  function finishRequest(request, response) {
    if (!request || _request !== request)
      return;
    const status = response?.status ?? 0;
    const place = status === 200 ? readReply(request, response.responseText) : null;
    retireRequest();
    if (!place)
      Logger.w("Location", `No usable ${request.kind} answer, status ${status}`);
    request.done(place, status);
  }

  function readReply(request, text) {
    try {
      return request.read(JSON.parse(text));
    } catch (e) {
      Logger.w("Location", `Failed to parse ${request.kind} data: ${e}`);
      return null;
    }
  }

  // Query geocoding API to convert location name to coordinates
  function geocode(name) {
    if (!name || !Retry.allowed(_geocodeRetry, Time.timestamp))
      return;
    const url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + encodeURIComponent(name);
    sendRequest("geocode", url, reply => Data.geocodedPlace(name, reply), (place, status) => {
      if (!place) {
        _geocodeRetry = Retry.failed(_geocodeRetry, status, Time.timestamp);
        return;
      }
      _geocodeRetry = Retry.initial();
      accept(place);
      update();
    });
  }

  // Fetch weather data from Open-Meteo API
  function fetchForecast(place) {
    const url = "https://api.open-meteo.com/v1/forecast?latitude=" + place.latitude + "&longitude=" + place.longitude + "&current_weather=true&current=relativehumidity_2m,surface_pressure,is_day&daily=temperature_2m_max,temperature_2m_min,weathercode,sunset,sunrise&timezone=auto";
    sendRequest("forecast", url, reply => Data.forecastPlace(place, reply, Time.timestamp), found => {
      if (found)
        accept(found);
    });
  }

  // Geolocate via IP address using ip-api.com (free, no key required) and make the
  // result the configured location
  function geolocateAndApply() {
    if (busy && _request.kind !== "forecast") {
      Logger.w("Location", "Geolocate skipped, a lookup is already in progress");
      return;
    }
    _updateHeld = false;
    sendRequest("address", "https://ip-api.com/json/", reply => Data.locatedPlace(_place, reply), place => {
      if (place) {
        accept(place);
        Settings.data.location.name = place.name;
      }
      // A failure looks nothing up that was not already waiting.
      if (place || _updateHeld)
        update();
    });
  }

  // --------------------------------
  function weatherSymbolFromCode(code) {
    var isDay = data.weather ? data.weather.current_weather.is_day : true;
    if (code === 0)
      return isDay ? "weather-sun" : "weather-moon";
    if (code === 1 || code === 2)
      return isDay ? "weather-cloud-sun" : "weather-moon-stars";
    if (code === 3)
      return "weather-cloud";
    if (code >= 45 && code <= 48)
      return "weather-cloud-haze";
    if (code >= 51 && code <= 67)
      return "weather-cloud-rain";
    if (code >= 80 && code <= 82)
      return "weather-cloud-rain";
    if (code >= 71 && code <= 77)
      return "weather-cloud-snow";
    if (code >= 71 && code <= 77)
      return "weather-cloud-snow";
    if (code >= 85 && code <= 86)
      return "weather-cloud-snow";
    if (code >= 95 && code <= 99)
      return "weather-cloud-lightning";
    return "weather-cloud";
  }

  // --------------------------------
  function taliaWeatherImageFromCode(code) {
    var isDay = data.weather ? data.weather.current_weather.is_day : true;
    if (code >= 40 && code <= 49)
      return Quickshell.shellDir + "/Assets/Talia/TaliaDazed.png";
    if (code >= 95 && code <= 99)
      return Quickshell.shellDir + "/Assets/Talia/TaliaFear.png";
    var wet = (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || (code >= 71 && code <= 77) || (code >= 85 && code <= 86);
    if (wet)
      return Quickshell.shellDir + "/Assets/Talia/TaliaSob.png";
    if ((code === 0 || code === 1 || code === 2) && isDay === false)
      return Quickshell.shellDir + "/Assets/Talia/TaliaVampire.png";
    if ((code === 0 && isDay === true) || code === 1 || code === 2)
      return Quickshell.shellDir + "/Assets/Talia/TaliaParty.png";
    return Quickshell.shellDir + "/Assets/Talia/TaliaBlank.png";
  }

  // --------------------------------
  function weatherDescriptionFromCode(code) {
    if (code === 0)
      return "Clear sky";
    if (code === 1)
      return "Mainly clear";
    if (code === 2)
      return "Partly cloudy";
    if (code === 3)
      return "Overcast";
    if (code === 45 || code === 48)
      return "Fog";
    if (code >= 51 && code <= 67)
      return "Drizzle";
    if (code >= 71 && code <= 77)
      return "Snow";
    if (code >= 80 && code <= 82)
      return "Rain showers";
    if (code >= 95 && code <= 99)
      return "Thunderstorm";
    return "Unknown";
  }

  // --------------------------------
  function celsiusToFahrenheit(celsius) {
    return Data.fahrenheit(celsius);
  }
}
