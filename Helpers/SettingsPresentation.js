.pragma library

// Presentation can bind before the settings provider has loaded its values.
function presentationSection(settings, section) {
    return settings.isLoaded ? settings.data[section] : settings.getDefaultValue([section]);
}
