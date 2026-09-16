// Candidate-only workaround for SPIRV-Cross descriptor-array qualifier loss.
// Keeps the installed MoltenVK implementation and capability reporting intact.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <objc/runtime.h>

// Metal's runtime compiler takes frontend arguments (a space, not '=').
// This selector is private: fail closed if a future OS removes it.
#ifndef UEFN_RESTRICT_TEST
static MTLCompileOptions *depthRetryOptions(MTLCompileOptions *options, NSError *error) {
    if (![error.localizedDescription containsString:@"bracket nesting level exceeded"]) return nil;
    MTLCompileOptions *retry = options ? [options copy] : [MTLCompileOptions new];
    if (![retry respondsToSelector:NSSelectorFromString(@"setAdditionalCompilerArguments:")]) return nil;
    NSString *existing = [retry valueForKey:@"additionalCompilerArguments"] ?: @"";
    if ([existing containsString:@"-fbracket-depth"]) return nil;
    [retry setValue:[existing stringByAppendingString:@" -fbracket-depth 2048"]
            forKey:@"additionalCompilerArguments"];
    fprintf(stderr, "[uefn-metal-restrict] retrying shader with bracket depth 2048\n");
    return retry;
}

static void captureDepthSource(NSString *source, NSError *error) {
    const char *directory = getenv("UEFN_METAL_FAILURE_DIR");
    if (!directory || ![error.localizedDescription containsString:@"bracket nesting level exceeded"]) return;
    NSString *path = [@(directory) stringByAppendingPathComponent:
        [NSUUID.UUID.UUIDString stringByAppendingString:@".metal"]];
    [source writeToFile:path atomically:YES encoding:NSUTF8StringEncoding error:nil];
    fprintf(stderr, "[uefn-metal-restrict] depth shader capture: %s\n", path.UTF8String);
}
#endif

NSString *UEFNPreserveArrayRestrict(NSString *source) {
    if (![source containsString:@"reinterpret_cast<device "]) return source;
    // Match only the buffer-array reference form emitted by SPIRV-Cross.
    NSRegularExpression *casts = [NSRegularExpression regularExpressionWithPattern:
        @"reinterpret_cast<device \\w+\\* constant \\(&\\)\\[(\\d+)\\]>\\((\\w+)\\.(\\w+)\\)"
        options:0 error:nil];
    NSMutableString *fixed = [source mutableCopy];
    NSUInteger count = 0;
    for (NSTextCheckingResult *cast in [[casts matchesInString:source options:0
            range:NSMakeRange(0, source.length)] reverseObjectEnumerator]) {
        NSString *size = [source substringWithRange:[cast rangeAtIndex:1]];
        NSString *object = [source substringWithRange:[cast rangeAtIndex:2]];
        NSString *member = [source substringWithRange:[cast rangeAtIndex:3]];
        NSString *parameterPattern = [NSString stringWithFormat:@"constant (\\w+)& %@\\b", object];
        NSRegularExpression *parameter = [NSRegularExpression regularExpressionWithPattern:parameterPattern options:0 error:nil];
        NSTextCheckingResult *binding = [parameter firstMatchInString:source options:0 range:NSMakeRange(0, source.length)];
        if (!binding) continue;
        NSString *type = [source substringWithRange:[binding rangeAtIndex:1]];
        NSString *declarationPattern = [NSString stringWithFormat:
            @"struct %@\\s*\\{[^}]*\\n[ \\t]*device \\w+\\* __restrict %@ \\[\\[id\\(\\d+\\)\\]\\]\\[%@\\];", type, member, size];
        NSRegularExpression *declaration = [NSRegularExpression regularExpressionWithPattern:declarationPattern options:0 error:nil];
        if (![declaration firstMatchInString:source options:0 range:NSMakeRange(0, source.length)]) continue;
        NSString *original = [source substringWithRange:cast.range];
        [fixed replaceCharactersInRange:cast.range withString:
            [original stringByReplacingOccurrencesOfString:@"* constant" withString:@"* __restrict constant"]];
        count++;
    }
    if (count) fprintf(stderr, "[uefn-metal-restrict] corrected %lu descriptor array cast(s)\n", (unsigned long)count);
    return fixed;
}

#ifndef UEFN_RESTRICT_TEST
__attribute__((constructor)) static void installRestrictFix(void) {
    @autoreleasepool {
        NSMutableSet *classes = [NSMutableSet set];
        for (id<MTLDevice> device in MTLCopyAllDevices()) {
            Class cls = object_getClass(device);
            if ([classes containsObject:cls]) continue;
            [classes addObject:cls];
            SEL sync = @selector(newLibraryWithSource:options:error:);
            Method method = class_getInstanceMethod(cls, sync);
            IMP original = method_getImplementation(method);
            IMP replacement = imp_implementationWithBlock(^id(id self, NSString *source, MTLCompileOptions *options, NSError **error) {
                NSString *fixed = UEFNPreserveArrayRestrict(source);
                NSError *failure = nil;
                id result = ((id (*)(id, SEL, NSString *, MTLCompileOptions *, NSError **))original)
                    (self, sync, fixed, options, &failure);
                MTLCompileOptions *retry = result ? nil : depthRetryOptions(options, failure);
                if (retry) {
                    captureDepthSource(fixed, failure);
                    failure = nil;
                    result = ((id (*)(id, SEL, NSString *, MTLCompileOptions *, NSError **))original)
                        (self, sync, fixed, retry, &failure);
                    fprintf(stderr, "[uefn-metal-restrict] depth retry %s\n", result ? "passed" : "failed");
                }
                if (error) *error = failure;
                return result;
            });
            class_replaceMethod(cls, sync, replacement, method_getTypeEncoding(method));
            SEL async = @selector(newLibraryWithSource:options:completionHandler:);
            Method asyncMethod = class_getInstanceMethod(cls, async);
            IMP originalAsync = method_getImplementation(asyncMethod);
            IMP replacementAsync = imp_implementationWithBlock(^(id self, NSString *source, MTLCompileOptions *options, MTLNewLibraryCompletionHandler handler) {
                NSString *fixed = UEFNPreserveArrayRestrict(source);
                ((void (*)(id, SEL, NSString *, MTLCompileOptions *, MTLNewLibraryCompletionHandler))originalAsync)
                    (self, async, fixed, options, ^(id<MTLLibrary> result, NSError *failure) {
                        MTLCompileOptions *retry = result ? nil : depthRetryOptions(options, failure);
                        if (!retry) { handler(result, failure); return; }
                        captureDepthSource(fixed, failure);
                        ((void (*)(id, SEL, NSString *, MTLCompileOptions *, MTLNewLibraryCompletionHandler))originalAsync)
                            (self, async, fixed, retry, ^(id<MTLLibrary> retried, NSError *retryError) {
                                fprintf(stderr, "[uefn-metal-restrict] depth retry %s\n", retried ? "passed" : "failed");
                                handler(retried, retryError);
                            });
                    });
            });
            class_replaceMethod(cls, async, replacementAsync, method_getTypeEncoding(asyncMethod));
            fprintf(stderr, "[uefn-metal-restrict] installed on %s\n", class_getName(cls));
        }
    }
}
#endif
