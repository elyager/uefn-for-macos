#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>
#include <dispatch/dispatch.h>
#include <stdio.h>
#include <unistd.h>
#include <objc/runtime.h>

static BOOL probe_enabled;
static BOOL focus_fix_enabled;
static BOOL focus_fix_applied;
static BOOL focus_fix_class_patched;
static NSUInteger focus_fix_attempts;

static BOOL probe_window_accepts_key(id self, SEL command)
{
    (void)self;
    (void)command;
    return YES;
}

static void probe_apply_focus_fix(void)
{
    if (!focus_fix_enabled || focus_fix_applied || focus_fix_attempts >= 10 || !NSApp)
        return;

    for (NSWindow *window in NSApp.windows)
    {
        if (!window.visible || ![window isKindOfClass:NSClassFromString(@"WineWindow")])
            continue;
        if (![window.title isEqualToString:@"Unreal Editor for Fortnite"])
            continue;

        if (!focus_fix_class_patched)
        {
            const char *types = method_getTypeEncoding(
                class_getInstanceMethod(NSWindow.class, @selector(canBecomeKeyWindow)));
            class_replaceMethod(window.class, @selector(canBecomeKeyWindow),
                                (IMP)probe_window_accepts_key, types);
            types = method_getTypeEncoding(
                class_getInstanceMethod(NSWindow.class, @selector(canBecomeMainWindow)));
            class_replaceMethod(window.class, @selector(canBecomeMainWindow),
                                (IMP)probe_window_accepts_key, types);
            focus_fix_class_patched = YES;
        }

        focus_fix_attempts++;
        [NSApp activateIgnoringOtherApps:YES];
        [window makeKeyAndOrderFront:nil];
        [window makeMainWindow];
        [window makeFirstResponder:window.contentView];
        focus_fix_applied = window.keyWindow && window.mainWindow;
        fprintf(stderr,
                "[uefn-window-probe] pid=%d focus-fix attempt=%lu class-patched=%d window=%p "
                "number=%ld accepts-key=%d active=%d key=%d main=%d first=%s\n",
                getpid(), (unsigned long)focus_fix_attempts, focus_fix_class_patched,
                window, (long)window.windowNumber, window.canBecomeKeyWindow,
                NSApp.active, window.keyWindow, window.mainWindow,
                window.firstResponder ? NSStringFromClass(window.firstResponder.class).UTF8String : "none");
        fflush(stderr);
        break;
    }
}

static void probe_log_view(NSView *view, NSUInteger depth)
{
    if (!view || depth > 4) return;

    CALayer *layer = view.layer;
    fprintf(stderr,
            "[uefn-window-probe] pid=%d view depth=%lu class=%s frame=%.0f,%.0f %.0fx%.0f hidden=%d "
            "hit=%d layer=%s layer-frame=%.0f,%.0f %.0fx%.0f layer-bounds=%.0f,%.0f %.0fx%.0f "
            "layer-hidden=%d scale=%.1f subviews=%lu\n",
            getpid(), (unsigned long)depth, NSStringFromClass(view.class).UTF8String,
            view.frame.origin.x, view.frame.origin.y, view.frame.size.width, view.frame.size.height,
            view.hidden, view.acceptsFirstResponder,
            layer ? NSStringFromClass(layer.class).UTF8String : "none",
            layer.frame.origin.x, layer.frame.origin.y, layer.frame.size.width, layer.frame.size.height,
            layer.bounds.origin.x, layer.bounds.origin.y, layer.bounds.size.width, layer.bounds.size.height,
            layer.hidden, layer.contentsScale, (unsigned long)view.subviews.count);

    for (NSView *child in view.subviews)
        probe_log_view(child, depth + 1);
}

static void probe_log_windows(void)
{
    if (!probe_enabled || !NSApp) return;

    probe_apply_focus_fix();

    NSArray<NSWindow *> *windows = NSApp.windows;
    fprintf(stderr, "[uefn-window-probe] pid=%d snapshot windows=%lu active=%d\n",
            getpid(), (unsigned long)windows.count, NSApp.active);

    for (NSWindow *window in windows)
    {
        NSView *content = window.contentView;
        fprintf(stderr,
                "[uefn-window-probe] pid=%d window=%p class=%s number=%ld title=%s "
                "frame=%.0f,%.0f %.0fx%.0f content=%.0f,%.0f %.0fx%.0f visible=%d key=%d main=%d "
                "level=%ld ignores-mouse=%d first=%s content-view=%s\n",
                getpid(), window, NSStringFromClass(window.class).UTF8String,
                (long)window.windowNumber, window.title.UTF8String ?: "",
                window.frame.origin.x, window.frame.origin.y, window.frame.size.width, window.frame.size.height,
                content.frame.origin.x, content.frame.origin.y, content.frame.size.width, content.frame.size.height,
                window.visible, window.keyWindow, window.mainWindow, (long)window.level,
                window.ignoresMouseEvents,
                window.firstResponder ? NSStringFromClass(window.firstResponder.class).UTF8String : "none",
                content ? NSStringFromClass(content.class).UTF8String : "none");
        probe_log_view(content, 0);
    }
    fflush(stderr);
}

@interface NSApplication (UEFNWindowProbe)
- (void)uefn_probe_sendEvent:(NSEvent *)event;
@end

@implementation NSApplication (UEFNWindowProbe)
- (void)uefn_probe_sendEvent:(NSEvent *)event
{
    NSEventType type = event.type;
    BOOL key_event = type == NSEventTypeKeyDown || type == NSEventTypeKeyUp;
    if (probe_enabled &&
        (type == NSEventTypeLeftMouseDown || type == NSEventTypeLeftMouseUp ||
         type == NSEventTypeRightMouseDown || type == NSEventTypeRightMouseUp ||
         type == NSEventTypeKeyDown || type == NSEventTypeKeyUp ||
         type == NSEventTypeScrollWheel))
    {
        NSWindow *window = event.window;
        NSView *content = window.contentView;
        NSView *hit = nil;
        if (content && !key_event)
        {
            NSPoint point = [content convertPoint:event.locationInWindow fromView:nil];
            hit = [content hitTest:point];
        }
        fprintf(stderr,
                "[uefn-window-probe] pid=%d event=%ld window=%p number=%ld point=%.0f,%.0f "
                "hit=%s first=%s keycode=%u chars=%s\n",
                getpid(), (long)type, window, (long)window.windowNumber,
                event.locationInWindow.x, event.locationInWindow.y,
                hit ? NSStringFromClass(hit.class).UTF8String : "none",
                window.firstResponder ? NSStringFromClass(window.firstResponder.class).UTF8String : "none",
                key_event ? event.keyCode : 0,
                key_event ? (event.charactersIgnoringModifiers.UTF8String ?: "") : "");
        fflush(stderr);
    }

    [self uefn_probe_sendEvent:event];
}
@end

__attribute__((constructor)) static void install_window_probe(void)
{
    const char *value = getenv("UEFN_WINDOW_PROBE");
    probe_enabled = value && value[0] == '1' && value[1] == '\0';
    if (!probe_enabled) return;
    value = getenv("UEFN_WINDOW_FOCUS_FIX");
    focus_fix_enabled = value && value[0] == '1' && value[1] == '\0';

    Method original = class_getInstanceMethod(NSApplication.class, @selector(sendEvent:));
    Method replacement = class_getInstanceMethod(NSApplication.class, @selector(uefn_probe_sendEvent:));
    method_exchangeImplementations(original, replacement);

    dispatch_async(dispatch_get_main_queue(), ^{
        static dispatch_source_t timer;
        timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0,
                                       dispatch_get_main_queue());
        dispatch_source_set_timer(timer, dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC),
                                  5 * NSEC_PER_SEC, NSEC_PER_SEC / 5);
        dispatch_source_set_event_handler(timer, ^{ probe_log_windows(); });
        dispatch_resume(timer);
        fprintf(stderr, "[uefn-window-probe] pid=%d installed\n", getpid());
        fflush(stderr);
    });
}
