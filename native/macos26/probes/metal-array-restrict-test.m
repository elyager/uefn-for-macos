// Pass captured original .metal files as arguments; requires a real Metal device.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
NSString *UEFNPreserveArrayRestrict(NSString *source);

int main(int argc, char **argv) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device || argc < 2) return 2;
        for (int i = 1; i < argc; i++) {
            NSString *source = [NSString stringWithContentsOfFile:@(argv[i])
                encoding:NSUTF8StringEncoding error:nil];
            if (!source) return 2;
            NSString *fixed = UEFNPreserveArrayRestrict(source);
            if ([fixed isEqual:source] ||
                ![fixed isEqual:UEFNPreserveArrayRestrict(fixed)]) return 3;
            NSString *unqualified = [source stringByReplacingOccurrencesOfString:
                @"__restrict" withString:@""];
            if (![unqualified isEqual:UEFNPreserveArrayRestrict(unqualified)]) return 4;
            MTLCompileOptions *options = [MTLCompileOptions new];
            options.languageVersion = MTLLanguageVersion4_0;
            NSString *compileSource = getenv("UEFN_TEST_INTERPOSE") ? source : fixed;
            NSError *error = nil;
            id<MTLLibrary> library = [device newLibraryWithSource:compileSource
                options:options error:&error];
            if (!library) { NSLog(@"%@", error); return 5; }
            id<MTLFunction> function = [library newFunctionWithName:@"main0"];
            if (![device newComputePipelineStateWithFunction:function error:&error]) {
                NSLog(@"%@", error); return 6;
            }
            dispatch_semaphore_t done = dispatch_semaphore_create(0);
            __block BOOL asyncPassed = NO;
            [device newLibraryWithSource:compileSource options:options
                completionHandler:^(id<MTLLibrary> result, NSError *failure) {
                    asyncPassed = result != nil;
                    if (failure) NSLog(@"%@", failure);
                    dispatch_semaphore_signal(done);
                }];
            if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW,
                30 * NSEC_PER_SEC)) || !asyncPassed) return 7;
            printf("PASS %s\n", argv[i]);
        }
        return 0;
    }
}
