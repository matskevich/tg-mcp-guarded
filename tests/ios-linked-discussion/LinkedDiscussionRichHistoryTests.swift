import Foundation
import XCTest
import CryptoKit
import SwiftSignalKit
import Postbox
import TelegramApi
@testable import TelegramCore

/// Offline characterization only. A hole is injected explicitly, not asserted to be the incident's cause.
/// Run ChannelTooLongOpenChatTests unchanged first to establish the pinned server/retention baseline.
final class LinkedDiscussionRichHistoryTests: StateSyncTestCase {
    private let groupId: Int64 = 880155
    private let rootId: Int32 = 5
    private let otherRootId: Int32 = 6
    private let targetId: Int32 = 8
    private let expectedTextDigest = "690c189c81f11613b74509c870944fe3507250ae35df895871c356a8ff781a99"
    private let expectedRichWireDigest = "53a4d03835bbf2bf5bb84f6b3542d13fcc06d1c8cd6bbfdf0a86e16c366ef596"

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

    private var generatedText: String { self.pieces.map { $0.text }.joined() }

    private func digest(_ data: Data) -> String {
        if #available(macOS 10.15, iOS 13.0, *) {
            return SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        }
        XCTFail("this fixture's SHA256 control requires an already available CryptoKit SDK/runtime")
        return ""
    }

    private func rich() -> Api.RichMessage {
        let texts: [Api.RichText] = self.pieces.map { piece in
            let plain = Api.RichText.textPlain(.init(text: piece.text))
            return piece.isURL ? .textAutoUrl(.init(text: plain)) : plain
        }
        return .richMessage(.init(flags: 0, blocks: [.pageBlockParagraph(.init(text: .textConcat(.init(texts: texts))))], photos: [], documents: []))
    }

    private func apiMessage(id: Int32, rich: Bool, root: Int32?, textOverride: String? = nil) -> Api.Message {
        var flags: Int32 = 1 << 8 // personal author, not channel send-as/post
        var reply: Api.MessageReplyHeader?
        if let root {
            flags |= 1 << 3
            reply = .messageReplyHeader(.init(flags: (1 << 4) | (1 << 1), replyToMsgId: root,
                replyToPeerId: nil, replyFrom: nil, replyMedia: nil, replyToTopId: root,
                quoteText: nil, quoteEntities: nil, quoteOffset: nil, todoItemId: nil, pollOption: nil, quoteRich: nil))
        }
        return .message(.init(flags: flags, flags2: rich ? 1 << 13 : 0, id: id,
            fromId: StateSyncApi.peerUser(774), fromBoostsApplied: nil, fromRank: nil,
            peerId: StateSyncApi.peerChannel(self.groupId), savedPeerId: nil, fwdFrom: nil,
            viaBotId: nil, viaBusinessBotId: nil, guestchatViaFrom: nil, replyTo: reply,
            date: self.baseDate + id, message: textOverride ?? (rich ? "" : self.generatedText),
            media: nil, replyMarkup: nil, entities: nil, views: nil, forwards: nil, replies: nil,
            editDate: nil, postAuthor: nil, groupedId: nil, reactions: nil, restrictionReason: nil,
            ttlPeriod: nil, quickReplyShortcutId: nil, effect: nil, factcheck: nil,
            reportDeliveryUntilDate: nil, paidMessageStars: nil, suggestedPost: nil,
            scheduleRepeatPeriod: nil, summaryFromLanguage: nil, richMessage: rich ? self.rich() : nil))
    }

    /// Exercises the *message* TL decoder and production Api.Message -> StoreMessage adapter.
    /// A directly fabricated StoreMessage attribute would miss an empty-body adaptation regression.
    private func decodedStore(_ api: Api.Message) throws -> StoreMessage {
        let wire = Buffer()
        api.serialize(wire, true)
        let decoded = try XCTUnwrap(Api.parse(Buffer(data: wire.makeData())) as? Api.Message)
        let again = Buffer()
        decoded.serialize(again, true)
        XCTAssertEqual(again.makeData(), wire.makeData(), "message wire roundtrip")
        return try XCTUnwrap(StoreMessage(apiMessage: decoded, accountPeerId: StateSyncFixture.accountPeerId, peerIsForum: false))
    }

    private func assertRichPage(_ attribute: RichTextMessageAttribute, file: StaticString = #filePath, line: UInt = #line) {
        let page = attribute.instantPage
        XCTAssertTrue(page.isComplete, file: file, line: line)
        XCTAssertFalse(page.rtl, file: file, line: line)
        XCTAssertTrue(page.noAnimatePaths.isEmpty, file: file, line: line)
        XCTAssertEqual(page.blocks.count, 1, file: file, line: line)
        guard case let .paragraph(.concat(texts))? = page.blocks.first else {
            return XCTFail("decoder: final paragraph/concat missing", file: file, line: line)
        }
        XCTAssertEqual(texts.count, 13, file: file, line: line)
        var plainCount = 0
        var urlCount = 0
        for text in texts {
            switch text {
            case .plain: plainCount += 1
            case .textAutoUrl: urlCount += 1
            default: XCTFail("unexpected rich piece: \(text)", file: file, line: line)
            }
        }
        XCTAssertEqual(plainCount, 9, file: file, line: line)
        XCTAssertEqual(urlCount, 4, file: file, line: line)
        XCTAssertEqual(texts.map { $0.plainText }.joined(), self.generatedText, file: file, line: line)
        XCTAssertEqual(self.digest(Data(texts.map { $0.plainText }.joined().utf8)), self.expectedTextDigest, file: file, line: line)
    }

    private func assertStored(_ message: Message, rich: Bool, threaded: Bool, peer: PeerId) throws {
        XCTAssertEqual(message.id, self.messageId(peer, self.targetId))
        XCTAssertEqual(message.author?.id, StateSyncFixture.userPeerId(774), "personal synthetic author must survive adaptation")
        XCTAssertEqual(message.threadId, threaded ? Int64(self.rootId) : 1, "channel control's normal default thread is 1; view location is nil")
        let attributes = message.attributes.compactMap { $0 as? RichTextMessageAttribute }
        XCTAssertFalse(message.attributes.contains { $0 is TypingDraftMessageAttribute })
        if rich {
            XCTAssertEqual(message.text, "", "rich must not be rescued by an ordinary text fallback")
            XCTAssertEqual(attributes.count, 1)
            self.assertRichPage(try XCTUnwrap(attributes.first))
        } else {
            XCTAssertTrue(attributes.isEmpty)
            XCTAssertEqual(message.text, self.generatedText)
            XCTAssertEqual(self.digest(Data(message.text.utf8)), self.expectedTextDigest)
        }
        let reply = message.attributes.compactMap { $0 as? ReplyMessageAttribute }.first
        if threaded {
            XCTAssertEqual(reply?.messageId, self.messageId(peer, self.rootId))
            XCTAssertEqual(reply?.threadMessageId, self.messageId(peer, self.rootId))
        } else {
            XCTAssertNil(reply)
        }
    }

    private func observe(_ peer: PeerId, thread: Int64?, keeping: Set<MessageId> = []) -> SignalRecorder<(MessageHistoryView, ViewUpdateType)> {
        let anchor = MessageIndex(id: self.messageId(peer, self.targetId), timestamp: self.baseDate + self.targetId)
        return self.fixture.observe(self.fixture.postbox.aroundMessageHistoryViewForLocation(.peer(peerId: peer, threadId: thread),
            anchor: .index(anchor), ignoreMessagesInTimestampRange: nil, ignoreMessageIds: [], count: 40,
            fixedCombinedReadStates: nil, topTaggedMessageIdNamespaces: [], tag: nil,
            appendMessagesFromTheSameGroup: false, namespaces: .all, orderStatistics: [],
            keepingMessageIdsUnderHoles: keeping) |> map { ($0.0, $0.1) })
    }

    private func assertVisible(_ view: MessageHistoryView, rich: Bool, threaded: Bool, peer: PeerId) throws {
        XCTAssertFalse(view.isLoading)
        let target = try XCTUnwrap(view.entries.first { $0.message.id == self.messageId(peer, self.targetId) }?.message,
                                  "history: target is absent even though its decoder assertion passed")
        try self.assertStored(target, rich: rich, threaded: threaded, peer: peer)
        if threaded {
            XCTAssertFalse(view.entries.contains { $0.message.id.id == 9 }, "another thread must not leak into this view")
        }
    }

    private func runCase(rich: Bool, threaded: Bool, recreateUnderHole: Bool) throws {
        XCTAssertEqual(self.generatedText.unicodeScalars.count, 12086)
        XCTAssertEqual(self.digest(Data(self.generatedText.utf8)), self.expectedTextDigest)
        let richWire = Buffer()
        self.rich().serialize(richWire, true)
        XCTAssertEqual(richWire.makeData().count, 12244)
        XCTAssertEqual(self.digest(richWire.makeData()), self.expectedRichWireDigest, "independent TL-vector/string encoding control")
        self.launchIdle() // existing ScriptedServer, never an authenticated/network account
        let peer = StateSyncFixture.channelPeerId(self.groupId)
        self.fixture.seedChannel(StateSyncFixture.makeChannel(id: peer, accessHash: 1, title: "synthetic discussion", isBroadcast: false), state: ChannelState(pts: 9, invalidatedPts: nil, synchronizedUntilMessageId: nil))
        self.fixture.seedPeers([StateSyncFixture.makeUser(id: StateSyncFixture.userPeerId(774), firstName: "synthetic author")])
        let root = try self.decodedStore(self.apiMessage(id: self.rootId, rich: false, root: nil, textOverride: "synthetic root"))
        let otherRoot = try self.decodedStore(self.apiMessage(id: self.otherRootId, rich: false, root: nil, textOverride: "other synthetic root"))
        let target = try self.decodedStore(self.apiMessage(id: self.targetId, rich: rich, root: threaded ? self.rootId : nil))
        let decoy = try self.decodedStore(self.apiMessage(id: 9, rich: false, root: self.otherRootId, textOverride: "wrong-thread control"))
        self.fixture.transaction { transaction -> Void in
            let _ = transaction.addMessages([root, otherRoot, target, decoy], location: .Random)
            for thread: Int64? in [nil, Int64(self.rootId), Int64(self.otherRootId)] {
                transaction.removeHole(peerId: peer, threadId: thread, namespace: Namespaces.Message.Cloud, space: .everywhere, range: 1 ... (Int32.max - 1))
            }
        }
        XCTAssertNotNil(self.fixture.message(self.messageId(peer, self.rootId)))
        try self.assertStored(try XCTUnwrap(self.fixture.message(self.messageId(peer, self.targetId))), rich: rich, threaded: threaded, peer: peer)
        let thread: Int64? = threaded ? Int64(self.rootId) : nil
        let open = self.observe(peer, thread: thread)
        let shown = try XCTUnwrap(open.wait(until: { !$0.isEmpty }).last?.0)
        try self.assertVisible(shown, rich: rich, threaded: threaded, peer: peer)
        let wrongThread = self.observe(peer, thread: Int64(self.otherRootId))
        let other = try XCTUnwrap(wrongThread.wait(until: { !$0.isEmpty }).last?.0)
        XCTAssertFalse(other.entries.contains { $0.message.id.id == self.targetId }, "thread identity, not just nonempty history")
        guard recreateUnderHole else { return }

        let holes = self.fixture.observe(self.fixture.postbox.messageHistoryHolesView())
        self.fixture.transaction { transaction -> Void in
            transaction.addHole(peerId: peer, threadId: thread, namespace: Namespaces.Message.Cloud, space: .everywhere, range: 1 ... 19)
        }
        let changed = try XCTUnwrap(open.wait(until: { values in values.contains { $0.1 == .FillHole } }).last?.0)
        try self.assertVisible(changed, rich: rich, threaded: threaded, peer: peer)
        let negative = self.observe(peer, thread: thread)
        let clipped = try XCTUnwrap(negative.wait(until: { !$0.isEmpty }).last?.0)
        XCTAssertTrue(clipped.isLoading, "negative control: a recreated view without retained ids must see the hole")
        XCTAssertTrue(clipped.entries.isEmpty)
        let retained = self.observe(peer, thread: thread, keeping: Set(shown.entries.map { $0.message.id }))
        try self.assertVisible(try XCTUnwrap(retained.wait(until: { !$0.isEmpty }).last?.0), rich: rich, threaded: threaded, peer: peer)
        holes.wait(until: { values in
            values.last?.entries.contains { entry in
                guard case let .peer(hole) = entry.hole, hole.peerId == peer, hole.threadId == thread, case .everywhere = entry.space else { return false }
                switch entry.direction {
                case let .aroundId(anchor): return anchor.id == self.targetId
                case let .range(start, end): return min(start.id, end.id) <= self.targetId && self.targetId <= max(start.id, end.id)
                }
            } ?? false
        })
        XCTAssertTrue(self.fixture.transaction { $0.getHoles(peerId: peer, threadId: thread, namespace: Namespaces.Message.Cloud, space: .everywhere, in: 1 ... 19).contains(Int(self.targetId)) } ?? false,
                      "retention must not suppress hole eligibility")
        self.fixture.transaction { transaction -> Void in
            let _ = transaction.addMessages([target], location: .Random) // synthetic refill through the same decoded StoreMessage
            transaction.removeHole(peerId: peer, threadId: thread, namespace: Namespaces.Message.Cloud, space: .everywhere, range: 1 ... 19)
        }
        self.fixture.eventually {
            self.fixture.transaction { $0.getHoles(peerId: peer, threadId: thread, namespace: Namespaces.Message.Cloud, space: .everywhere, in: 1 ... 19).isEmpty } ?? false
        }
        let refilled = self.observe(peer, thread: thread)
        try self.assertVisible(try XCTUnwrap(refilled.wait(until: { !$0.isEmpty }).last?.0), rich: rich, threaded: threaded, peer: peer)
    }

    func testRichFieldLossIsADecoderNegativeControl() throws {
        let emptyWithoutField = try self.decodedStore(self.apiMessage(id: self.targetId, rich: false, root: self.rootId, textOverride: ""))
        let emptyWithField = try self.decodedStore(self.apiMessage(id: self.targetId, rich: true, root: self.rootId))
        XCTAssertEqual(emptyWithoutField.text, emptyWithField.text)
        XCTAssertTrue(emptyWithoutField.attributes.compactMap { $0 as? RichTextMessageAttribute }.isEmpty)
        let attribute = try XCTUnwrap(emptyWithField.attributes.compactMap { $0 as? RichTextMessageAttribute }.first)
        self.assertRichPage(attribute)
    }

    func testOrdinaryPeerInitial() throws { try self.runCase(rich: false, threaded: false, recreateUnderHole: false) }
    func testRichPeerInitial() throws { try self.runCase(rich: true, threaded: false, recreateUnderHole: false) }
    func testOrdinaryThreadInitial() throws { try self.runCase(rich: false, threaded: true, recreateUnderHole: false) }
    func testRichThreadInitial() throws { try self.runCase(rich: true, threaded: true, recreateUnderHole: false) }
    func testOrdinaryPeerHoleRecreated() throws { try self.runCase(rich: false, threaded: false, recreateUnderHole: true) }
    func testRichPeerHoleRecreated() throws { try self.runCase(rich: true, threaded: false, recreateUnderHole: true) }
    func testOrdinaryThreadHoleRecreated() throws { try self.runCase(rich: false, threaded: true, recreateUnderHole: true) }
    func testRichThreadHoleRecreated() throws { try self.runCase(rich: true, threaded: true, recreateUnderHole: true) }
}
