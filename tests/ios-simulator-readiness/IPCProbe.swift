import XCTest
import UIKit

final class Issue89SimulatorIPCProbe: XCTestCase {
    func testRealSimulatorXCTestExecutes() {
        #if targetEnvironment(simulator)
        XCTAssertGreaterThan(UIScreen.main.bounds.width, 0)
        XCTAssertGreaterThan(UIScreen.main.bounds.height, 0)
        #else
        XCTFail("simulator-only characterization must not run as a host or device test")
        #endif
    }
}
