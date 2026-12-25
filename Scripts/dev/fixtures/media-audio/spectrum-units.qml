import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/DemandRegistry.js" as DemandRegistry
import "Helpers"
import qs.Commons

ShellRoot {
  id: root
  property var log: []
  property bool withdrawWhileAcquiring: false

  Component {
    id: leaseFactory
    DemandLease {
      id: lease
      label: "view"
      acquire: label => {
        root.log.push("+" + label);
        if (root.withdrawWhileAcquiring)
          lease.wanted = false;
        return label;
      }
      release: receipt => {
        root.log.push("-" + receipt);
      }
    }
  }

  function registry() {
    const counts = [];
    const demand = DemandRegistry.create(count => counts.push(count));
    return [demand, counts];
  }

  function leased(actions) {
    root.log = [];
    const lease = leaseFactory.createObject(root);
    actions(lease);
    return root.log;
  }

  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      Component.onCompleted: run([same("equal labels are separate demand", () => {
        const [demand, counts] = root.registry();
        const first = demand.acquire("card"), second = demand.acquire("card");
        return [demand.release(first), demand.release(first), demand.count(), demand.release(second), counts];
      }, [true, false, 1, true, [1, 2, 1, 0]]), same("foreign and missing receipts change nothing", () => {
        const [demand, counts] = root.registry();
        demand.acquire("card");
        const other = root.registry()[0].acquire("card");
        return [demand.release(null), demand.release(undefined), demand.release(other), demand.release({
                                                                                                         label: "card"
                                                                                                       }), counts];
      }, [false, false, false, false, [1]]), same("a name is one slot and never a receipt", () => {
        const [demand, counts] = root.registry();
        demand.registerName("card");
        demand.registerName("card");
        const receipt = demand.acquire("card");
        demand.unregisterName("card");
        const left = [demand.count(), demand.hasName("card")];
        demand.release(receipt);
        return [left, demand.unregisterName("card"), counts];
      }, [[1, false], false, [1, 2, 1, 0]]), same("prototype names are ordinary names", () => {
        const demand = root.registry()[0];
        return ["constructor", "__proto__"].map(name => [demand.hasName(name), demand.registerName(name), demand.hasName(name)]);
      }, [[false, true, true], [false, true, true]]), same("a lease follows the wish for it", () => root.leased(lease => {
        lease.wanted = true;
        lease.label = "renamed";
        lease.wanted = true;
        lease.wanted = false;
        lease.wanted = true;
      }), ["+view", "-view", "+renamed"]), same("a lease withdrawn while acquiring is given back", () => {
        root.withdrawWhileAcquiring = true;
        const log = root.leased(lease => lease.wanted = true);
        root.withdrawWhileAcquiring = false;
        return log;
      }, ["+view", "-view"]),
                                  {
                                    name: "destroying a lease gives back what it holds",
                                    act: () => root.leased(lease => {
                                      lease.wanted = true;
                                      lease.destroy();
                                    }),
                                    until: () => root.log.join() === "+view,-view"
                                  },
                                  {
                                    name: "destroying an idle lease gives back nothing",
                                    act: () => root.leased(lease => lease.destroy()),
                                    settle: 4,
                                    until: () => root.log.length === 0
                                  }
                                 ])
    }
  }
}
