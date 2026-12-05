// Classifies every audio file in a directory with Apple's SoundAnalysis and prints
// "<name>\t<json of class -> max confidence>" per file (for scoring sound candidates).
// Usage: swift tools/classify_json.swift <dir>
import AVFoundation
import Foundation
import SoundAnalysis

final class Collector: NSObject, SNResultsObserving {
    var scores: [String: Double] = [:]
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { return }
        for c in r.classifications where c.confidence > 0.05 {
            scores[c.identifier] = max(scores[c.identifier] ?? 0, c.confidence)
        }
    }
}

let dir = URL(fileURLWithPath: CommandLine.arguments[1])
let files = try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)
    .filter { ["wav", "m4a", "mp3"].contains($0.pathExtension) }
    .sorted { $0.lastPathComponent < $1.lastPathComponent }
for f in files {
    let name = f.deletingPathExtension().lastPathComponent
    do {
        let analyzer = try SNAudioFileAnalyzer(url: f)
        let req = try SNClassifySoundRequest(classifierIdentifier: .version1)
        req.windowDuration = CMTime(seconds: 1.0, preferredTimescale: 48000)
        let col = Collector()
        try analyzer.add(req, withObserver: col)
        analyzer.analyze()
        let top = col.scores.filter { $0.value > 0.1 }.mapValues { (($0 * 100).rounded()) / 100 }
        let data = try JSONSerialization.data(withJSONObject: top)
        print("\(name)\t\(String(data: data, encoding: .utf8)!)")
    } catch {
        print("\(name)\t{}")
    }
}
