.pragma library

function relabelRows(model, translate) {
  for (let index = 0; index < model.count; ++index)
    model.setProperty(index, "name", translate(model.get(index).labelKey));
}
