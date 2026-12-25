import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Widgets

ShellRoot {
  Window {
    width: 600
    height: 300
    visible: true
    Item {
      id: host
      y: 200
      width: 100
      height: 40
      NScrollText {
        id: marquee
        maxWidth: 100
        waitBeforeScrolling: 200
        scrollMode: NScrollText.ScrollMode.Hover
        text: "A title that is much longer than the space it has"
      }
    }
    SharedControlSteps {
      id: steps
      readonly property Item strip: one(marquee, item => item.spacing === 50)
      property real seen: 0

      function moving() {
        return marquee.scrollState === NScrollText.ScrollState.Scrolling && strip.x < 0;
      }
      function atRest() {
        return marquee.scrollState === NScrollText.ScrollState.None && strip.x === 0;
      }
      function scrolls(name, act) {
        return {
          name: name,
          act: act,
          until: () => moving()
        };
      }
      // Looked at again well after the wait and the reset could have fired.
      function stays(name, act) {
        return {
          name: name,
          act: act,
          settle: 15,
          until: () => atRest()
        };
      }

      Component.onCompleted: run([scrolls("forced hover scrolls", () => marquee.forcedHover = true),
                                  {
                                    name: "choosing Never stops it at once",
                                    act: () => {
                                      marquee.scrollMode = NScrollText.ScrollMode.Never;
                                      if (!atRest())
                                        throw new Error("state " + marquee.scrollState + " at " + strip.x);
                                    }
                                  },
                                  stays("and it stays stopped", () => {}), scrolls("choosing Always starts it after the wait", () => marquee.scrollMode = NScrollText.ScrollMode.Always),
                                  {
                                    name: "it keeps scrolling",
                                    act: () => seen = strip.x,
                                    settle: 15,
                                    until: () => moving() && strip.x !== seen
                                  },
                                  {
                                    name: "new text starts from the beginning and waits",
                                    act: () => {
                                      marquee.text = "Another title that is also much longer than its space";
                                      if (strip.x !== 0 || marquee.scrollState === NScrollText.ScrollState.Scrolling)
                                        throw new Error("state " + marquee.scrollState + " at " + strip.x);
                                    },
                                    until: () => moving()
                                  },
                                  stays("text that fits does not scroll", () => marquee.text = "Hi"), scrolls("long text scrolls again", () => marquee.text = "A title that is much longer than the space it has"), stays("a hidden title is at rest", () => host.visible = false), scrolls("and resumes when shown", () => host.visible = true),
                                  {
                                    name: "Hover without a pointer glides back",
                                    act: () => {
                                      marquee.forcedHover = false;
                                      marquee.scrollMode = NScrollText.ScrollMode.Hover;
                                      if (marquee.scrollState !== NScrollText.ScrollState.Resetting)
                                        throw new Error("state " + marquee.scrollState);
                                    },
                                    until: () => atRest()
                                  },
                                  stays("and does not start by itself", () => {})])
    }
  }
}
