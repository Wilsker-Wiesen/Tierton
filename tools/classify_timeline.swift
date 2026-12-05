// Classifies one audio file window by window (1 s windows, 0.5 s hop) and prints one JSON object
// per window: {"t": start seconds, "s": {class: confidence}} – used to cut out the best stretch.
// Usage: swift tools/classify_timeline.swift <file>
import AVFoundation
import Foundation
import SoundAnalysis

final class Timeline: NSObject, SNResultsObserving {
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { return }
        var s: [String: Double] = [:]
        for c in r.classifications where c.confidence > 0.05 { s[c.identifier] = (c.confidence * 100).rounded() / 100 }
        let obj: [String: Any] = ["t": r.timeRange.start.seconds, "s": s]
        if let d = try? JSONSerialization.data(withJSONObject: obj) { print(String(data: d, encoding: .utf8)!) }
    }
}

let url = URL(fileURLWithPath: CommandLine.arguments[1])
let analyzer = try SNAudioFileAnalyzer(url: url)
let req = try SNClassifySoundRequest(classifierIdentifier: .version1)
req.windowDuration = CMTime(seconds: 1.0, preferredTimescale: 48000)
req.overlapFactor = 0.5
let tl = Timeline()
try analyzer.add(req, withObserver: tl)
analyzer.analyze()
