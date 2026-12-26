import AppKit

let target = URL(fileURLWithPath: CommandLine.arguments[1])
for i in [16, 32, 128, 256, 512] {
  for scale in [1, 2] {
    let n = CGFloat(i * scale)
    let image = NSImage(size: NSSize(width: n, height: n))
    image.lockFocus()
    let tx = NSAffineTransform()
    tx.scale(by: n / 1024)
    tx.concat()
    let shadow = NSShadow()
    shadow.shadowColor = NSColor.black.withAlphaComponent(0.2)
    shadow.shadowBlurRadius = 28
    shadow.shadowOffset = NSSize(width: 0, height: -18)
    let square = NSBezierPath(
      roundedRect: NSRect(x: 98, y: 98, width: 828, height: 828), xRadius: 190, yRadius: 190)
    NSGraphicsContext.saveGraphicsState()
    shadow.set()
    NSColor.white.setFill()
    square.fill()
    NSGraphicsContext.restoreGraphicsState()
    NSGradient(starting: NSColor.white, ending: NSColor(white: 0.93, alpha: 1))!.draw(
      in: square, angle: -90)
    for (j, h) in [148, 342, 236, 425, 135].enumerated() {
      (j == 2 ? NSColor.systemRed : NSColor(srgbRed: 0.105, green: 0.129, blue: 0.18, alpha: 1))
        .setFill()
      NSBezierPath(
        roundedRect: NSRect(x: 257 + 114 * j, y: 512 - h / 2, width: 56, height: h), xRadius: 28,
        yRadius: 28
      ).fill()
    }
    image.unlockFocus()
    let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
    let png = bitmap.representation(using: .png, properties: [:])!
    try! png.write(
      to: target.appendingPathComponent("icon_\(i)x\(i)" + (scale == 1 ? "" : "@2x") + ".png"))
  }
}
