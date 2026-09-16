// Run normally (expected rejection), then with UEFN_TEST_INTERPOSE=1 and the shim.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main(void) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return 2;
        NSMutableString *source = [@"#include <metal_stdlib>\nusing namespace metal;\n"
            "kernel void main0(device uint *out [[buffer(0)]]) {" mutableCopy];
        for (int i = 0; i < 300; i++) [source appendString:@"{"];
        [source appendString:@"out[0]=123;"];
        for (int i = 0; i < 300; i++) [source appendString:@"}"];
        [source appendString:@"}"];
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.languageVersion = MTLLanguageVersion4_0;
        NSError *error = nil;
        id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
        if (!getenv("UEFN_TEST_INTERPOSE")) {
            if (library || ![error.localizedDescription containsString:@"bracket nesting level exceeded"]) return 3;
            puts("PASS baseline rejects depth 300");
            return 0;
        }
        if (!library) { NSLog(@"%@", error); return 4; }
        if ([options respondsToSelector:NSSelectorFromString(@"additionalCompilerArguments")] &&
            [[options valueForKey:@"additionalCompilerArguments"] length]) return 5;
        id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:
            [library newFunctionWithName:@"main0"] error:&error];
        if (!pipeline) return 6;
        id<MTLBuffer> buffer = [device newBufferWithLength:sizeof(uint32_t) options:MTLResourceStorageModeShared];
        id<MTLCommandQueue> queue = [device newCommandQueue];
        id<MTLCommandBuffer> commands = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:buffer offset:0 atIndex:0];
        [encoder dispatchThreads:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(1, 1, 1)];
        [encoder endEncoding];
        [commands commit];
        [commands waitUntilCompleted];
        if (commands.status != MTLCommandBufferStatusCompleted || *(uint32_t *)buffer.contents != 123) return 7;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block BOOL passed = NO;
        [device newLibraryWithSource:source options:options completionHandler:^(id<MTLLibrary> result, NSError *failure) {
            passed = result != nil && failure == nil;
            dispatch_semaphore_signal(done);
        }];
        if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 30 * NSEC_PER_SEC)) || !passed) return 8;
        if ([device newLibraryWithSource:@"invalid shader syntax" options:options error:nil]) return 9;
        puts("PASS sync/async depth retry, unchanged options, GPU output 123, unrelated error preserved");
        return 0;
    }
}
