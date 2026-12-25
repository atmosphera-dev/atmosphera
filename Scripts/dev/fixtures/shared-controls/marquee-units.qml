import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/MarqueeState.js" as Marquee
import qs.Commons
import qs.Widgets

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      readonly property int hover: NScrollText.ScrollMode.Hover
      function next(state, event, inputs) {
        return Marquee.nextState(state, event, Object.assign({
                                                               mode: Marquee.Always,
                                                               overflows: true,
                                                               presented: true,
                                                               hovered: false,
                                                               forcedHover: false
                                                             }, inputs));
      }
      Component.onCompleted: run([same("the values match the widget's enums", () => [Marquee.Never, Marquee.Always, Marquee.Idle, Marquee.Scrolling, Marquee.Resetting, Marquee.Waiting], [NScrollText.ScrollMode.Never, NScrollText.ScrollMode.Always, NScrollText.ScrollState.None, NScrollText.ScrollState.Scrolling, NScrollText.ScrollState.Resetting,
                                                                                                                                                                                           NScrollText.ScrollState.Waiting]), same("Never, fitting text and a hidden text stop every state", () => [Marquee.Scrolling, Marquee.Resetting, Marquee.Waiting].map(state
                                                                                                                                                                                                                                                                                                                                                               => [

                                                                                                                                                                                                                                                                                                                                                               {
                                                                                                                                                                                                                                                                                                                                                                 mode: Marquee.Never
                                                                                                                                                                                                                                                                                                                                                               },
                                                                                                                                                                                                                                                                                                                                                               {
                                                                                                                                                                                                                                                                                                                                                                 overflows:
                                                                                                                                                                                                                                                                                                                                                                 false

                                                                                                                                                                                                                                                                                                                                                               },
                                                                                                                                                                                                                                                                                                                                                               {
                                                                                                                                                                                                                                                                                                                                                                 presented:
                                                                                                                                                                                                                                                                                                                                                                 false

                                                                                                                                                                                                                                                                                                                                                               }
                                 ].map(input => next(state, "inputs", input))), [[0, 0, 0], [0, 0, 0], [0, 0, 0]]), same("Always waits once, then scrolls", () => [next(Marquee.Idle, "inputs"), next(Marquee.Waiting, "inputs"), next(Marquee.Waiting, "waited"), next(Marquee.Scrolling, "inputs")], [Marquee.Waiting, Marquee.Waiting, Marquee.Scrolling,
                                                                                                                                                                                                                                                                                                        Marquee.Scrolling]), same(
                                    "a wait that ended after its state is ignored", () => [next(Marquee.Resetting, "waited"), next(Marquee.Idle, "waited", {
                                                                                                                                     mode: Marquee.Never
                                                                                                                                   })], [Marquee.Resetting, Marquee.Idle]), same("the pointer pauses Always, forced hover does not", () => [next(Marquee.Scrolling, "inputs", {
                                                                                                                                                                                                                                                   hovered: true
                                                                                                                                                                                                                                                 }), next(Marquee.Waiting, "inputs", {
                                                                                                                                                                                                                                                            hovered: true
                                                                                                                                                                                                                                                          }), next(Marquee.Scrolling, "inputs", {
                                                                                                                                                                                                                                                                     forcedHover: true
                                                                                                                                                                                                                                                                   })], [Marquee.Resetting, Marquee.Idle, Marquee.Scrolling]), same(
                                    "after a reset Always waits again, unless still paused", () => [next(Marquee.Resetting, "reset"), next(Marquee.Resetting, "reset", {
                                                                                                                                             hovered: true
                                                                                                                                           }), next(Marquee.Resetting, "inputs")], [Marquee.Waiting, Marquee.Idle, Marquee.Resetting]), same("Hover follows the pointer or the forced hover", () => [next(Marquee.Idle, "inputs", {
                                                                                                                                                                                                                                                                                                            mode: hover,
                                                                                                                                                                                                                                                                                                            hovered: true
                                                                                                                                                                                                                                                                                                          }), next(Marquee.Idle, "inputs", {
                                                                                                                                                                                                                                                                                                                     mode: hover,
                                                                                                                                                                                                                                                                                                                     forcedHover: true
                                                                                                                                                                                                                                                                                                                   }), next(Marquee.Scrolling, "inputs", {
                                                                                                                                                                                                                                                                                                                              mode: hover
                                                                                                                                                                                                                                                                                                                            }), next(Marquee.Idle, "inputs", {
                                                                                                                                                                                                                                                                                                                                       mode: hover
                                                                                                                                                                                                                                                                                                                                     })], [Marquee.Scrolling,
                                                                                                                                                                                                                                                                                                                                           Marquee.Scrolling,
                                                                                                                                                                                                                                                                                                                                           Marquee.Resetting,
                                                                                                                                                                                                                                                                                                                                           Marquee.Idle]), same(
                                    "new text starts over", () => [next(Marquee.Scrolling, "content"), next(Marquee.Scrolling, "content", {
                                                                                                              mode: hover
                                                                                                            }), next(Marquee.Scrolling, "content", {
                                                                                                                       mode: hover,
                                                                                                                       hovered: true
                                                                                                                     })], [Marquee.Waiting, Marquee.Idle, Marquee.Scrolling])])
    }
  }
}
