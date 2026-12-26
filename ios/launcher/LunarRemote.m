// ⋮ › Server: play on a computer's server (bunker-server -listen) instead of this device's own. The game, the
// launcher and the pages still talk to 127.0.0.1, where Lunar Tear's forwarder (LunarForward) takes each
// connection on to the computer, so nothing else changes. No name set: this device's own server, as before.
#import <UIKit/UIKit.h>
#include <stdlib.h>
#include "liblunar.h"
#import "LTTexts.h"

static NSString *const kServerKey = @"BunkerServerHost";

/** The computer's name or address, or nil to play on this device. */
NSString *LTServerHost(void) {
    NSString *host = [[NSUserDefaults.standardUserDefaults stringForKey:kServerKey] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    return host.length ? host : nil;
}

static NSString *Take(char *value) {
    NSString *text = value ? [NSString stringWithUTF8String:value] : nil;
    free(value);
    return text ?: @"";
}

// In place of LunarStart, after LunarSetPortOffset; not on the main thread. Then this device's Display,
// Controller, day markers and language pack are taken from the computer, which the game reads as it next
// starts. A sync that fails is in the server log (LunarSync logs it) and play goes on with the files here.
NSString *LTPlayOnServer(NSString *host, NSString *toolsRoot, NSString *saves, NSString *serverRoot) {
    NSString *error = Take(LunarForward((char *)host.UTF8String));
    if (error.length) return error;
    Take(LunarSync((char *)toolsRoot.fileSystemRepresentation, (char *)saves.fileSystemRepresentation, (char *)serverRoot.fileSystemRepresentation));
    return @"";
}

/** Whether the forwarder plays on a Lunar Tear server as its own project runs it (mobile/lunar_tear.go). It has no
 *  Archive and no Pod Programs: the forwarder shows a page saying so, and the launcher opens this device's own Archive. */
BOOL LTServerIsLunarTear(void) {
    return [Take(LunarServerKind()) isEqualToString:@"lunar-tear"];
}

/** The computer's pages through the forwarder: Pod Programs at 8090, the Archive at 8091, plus the build's offset. */
NSString *LTServerPage(int port) {
    NSNumber *offset = [NSBundle.mainBundle objectForInfoDictionaryKey:@"LunarPortOffset"];
    return [NSString stringWithFormat:@"http://127.0.0.1:%d", port + offset.intValue];
}

/** Asks for the computer's name; changed runs on the main thread when it is another. */
void LTAskServer(UIViewController *presenter, void (^changed)(void)) {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:T(@"launcher.server.title")
        message:T(@"launcher.server.hint") preferredStyle:UIAlertControllerStyleAlert];
    [alert addTextFieldWithConfigurationHandler:^(UITextField *field) {
        field.text = LTServerHost();
        field.placeholder = T(@"launcher.server.this_device");
        field.keyboardType = UIKeyboardTypeURL;
        field.autocapitalizationType = UITextAutocapitalizationTypeNone;
        field.autocorrectionType = UITextAutocorrectionTypeNo;
        field.clearButtonMode = UITextFieldViewModeAlways;
    }];
    __weak UIAlertController *weakAlert = alert;
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:nil]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) {
        NSString *host = [weakAlert.textFields.firstObject.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] ?: @"";
        if ([host isEqualToString:LTServerHost() ?: @""]) return;
        [NSUserDefaults.standardUserDefaults setObject:host forKey:kServerKey];
        changed();
    }]];
    [presenter presentViewController:alert animated:YES completion:nil];
}
