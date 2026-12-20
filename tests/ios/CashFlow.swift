import XCTest
final class CashFlow: XCTestCase {
    func testExchange() {
        let app = XCUIApplication()
        app.launchArguments = ["--demo"]
        app.launch()
        app.buttons["Withdraw"].tap()
        app.buttons["$5"].tap()
        app.buttons["Preview on card"].tap()
        XCTAssertTrue(app.staticTexts["Take out $5.00?"].exists)
        let hold = app.staticTexts["Hold for 2 seconds"]
        XCTAssertTrue(hold.waitForExistence(timeout: 3))
        guard hold.exists else { print(app.debugDescription); return }
        hold.press(forDuration: 0.25)
        XCTAssertTrue(hold.exists)
        hold.press(forDuration: 2.3)
        let receipt = app.buttons["Cash exchanged"]
        XCTAssertTrue(receipt.waitForExistence(timeout: 4))
        guard receipt.exists else { print(app.debugDescription); return }
        XCTAssertTrue(app.staticTexts["Give $5.00"].exists)
        receipt.tap()
        XCTAssertTrue(app.staticTexts["$37.50"].waitForExistence(timeout: 4))
        app.buttons["Deposit"].tap()
        app.buttons["$10"].tap()
        XCTAssertFalse(app.buttons["Preview on card"].exists)
        app.buttons["Review deposit"].tap()
        XCTAssertTrue(app.buttons["I received $10.00"].waitForExistence(timeout: 3))
        app.buttons["Cancel"].tap()
        XCTAssertTrue(app.staticTexts["$37.50 → $47.50"].waitForExistence(timeout: 3))
        app.buttons["Review deposit"].tap()
        app.buttons["I received $10.00"].tap()
        XCTAssertTrue(app.staticTexts["$47.50"].waitForExistence(timeout: 4))
        app.buttons["Bluetooth test"].tap()
        XCTAssertTrue(app.buttons["Send test"].waitForExistence(timeout: 3))
    }
}
