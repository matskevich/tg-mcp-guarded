import XCTest
import UIKit
import CryptoKit
import TelegramCore
@testable import InstantPageUI

/// Separate UI primitive gate, deliberately not an app/bubble/intended-device acceptance claim.
/// The full V2 page entry requires app PresentationStrings (see RichTextV2FrameParityTests).
final class LinkedDiscussionRichParagraphLayoutTests: XCTestCase {
    private var pieces: [(text: String, isURL: Bool)] {
        var plain = (0 ..< 9).map { "segment\($0): " + String(repeating: "alpha beta gamma ", count: 70) }
        let urls = (0 ..< 4).map { "https://example.invalid/synthetic/\($0)" }
        let padding = 12086 - plain.reduce(0, { $0 + $1.unicodeScalars.count }) - urls.reduce(0, { $0 + $1.unicodeScalars.count })
        plain[8] += String(repeating: "z", count: padding)
        var result: [(String, Bool)] = []
        for i in plain.indices {
            result.append((plain[i], false))
            if i < urls.count { result.append((urls[i], true)) }
        }
        return result
    }

    private func visibleParagraph(_ item: InstantPageTextItem?) -> Bool {
        guard let item, item.attributedString.length > 0, item.frame.width > 0, item.frame.height > 0 else { return false }
        return item.lines.contains { line in line.frame.width > 0 && line.frame.height > 0 && line.frame.intersects(item.frame) }
    }

    func testFinalCompleteRichParagraphHasVisibleNonzeroLayoutWithEmptyOrdinaryBody() throws {
        let ordinaryBody = ""
        XCTAssertTrue(ordinaryBody.isEmpty)
        let text = self.pieces.map { $0.text }.joined()
        XCTAssertEqual(text.unicodeScalars.count, 12086)
        if #available(macOS 10.15, iOS 13.0, *) {
            XCTAssertEqual(SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined(),
                           "690c189c81f11613b74509c870944fe3507250ae35df895871c356a8ff781a99")
        } else {
            XCTFail("this fixture's SHA256 control requires CryptoKit")
        }
        XCTAssertEqual(self.pieces.filter { !$0.isURL }.count, 9)
        XCTAssertEqual(self.pieces.filter { $0.isURL }.count, 4)
        let rich = RichText.concat(self.pieces.map { $0.isURL ? .textAutoUrl(text: .plain($0.text)) : .plain($0.text) })
        let page = InstantPage(blocks: [.paragraph(rich)], rawMedia: [:], isComplete: true, rtl: false, url: "", views: nil)
        XCTAssertTrue(page.isComplete)
        XCTAssertFalse(page.rtl)
        guard case let .paragraph(paragraph)? = page.blocks.first else { return XCTFail("missing paragraph") }
        let style = InstantPageTextStyleStack()
        style.push(.fontSize(17.0))
        style.push(.textColor(.darkGray))
        style.push(.linkColor(.blue))
        let attributed = attributedStringForRichText(paragraph, styleStack: style)
        XCTAssertEqual(attributed.string, text, "layout must use the rich paragraph, not ordinaryBody")
        let (item, _, size) = layoutTextItem(attributed, boundingWidth: 320.0, offset: .zero, computeRevealCharacterRects: true)
        let paragraphItem = try XCTUnwrap(item, "layout: decoded paragraph produced no text item")
        XCTAssertGreaterThan(size.width, 0)
        XCTAssertGreaterThan(size.height, 0)
        XCTAssertTrue(self.visibleParagraph(paragraphItem))
        XCTAssertGreaterThan(paragraphItem.lines.count, 1, "12086 characters must not become a hidden/truncated single line")
        XCTAssertEqual(paragraphItem.attributedString.string, text)
        let color = try XCTUnwrap(paragraphItem.attributedString.attribute(.foregroundColor, at: 0, effectiveRange: nil) as? UIColor)
        XCTAssertGreaterThan(color.cgColor.alpha, 0, "nonzero geometry with invisible text is insufficient")
        // Item geometry, glyph-bearing text and alpha are checked; a real viewport/bubble is NOT instantiated.
    }

    func testEmptyOrdinaryBodyIsANegativeVisibleParagraphControl() {
        let (item, _, _) = layoutTextItem(NSAttributedString(string: ""), boundingWidth: 320.0, offset: .zero)
        XCTAssertFalse(self.visibleParagraph(item), "the failed representation must not satisfy the UI primitive gate")
    }
}
