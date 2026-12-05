import QtQml
import "PluginContract.js" as Contract

// Module access for consumers installed at a different depth than their source.
QtObject {
  function initialProperties(entryPoint, api, context, declared) {
    return Contract.initialProperties(entryPoint, api, context, declared);
  }

  function acceptsApi(entryPoint, api): bool {
    return Contract.acceptsApi(entryPoint, api);
  }

  function contextNames(entryPoint) {
    return Contract.contextNames(entryPoint);
  }
}
