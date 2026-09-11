/* Compile and execute SPIRV-Cross's generated linear compute derivative MSL. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main(int argc, const char *argv[])
{
    @autoreleasepool
    {
        if (argc != 2)
        {
            fprintf(stderr, "usage: %s generated.metal\n", argv[0]);
            return 1;
        }

        NSError *error = nil;
        NSString *path = [NSString stringWithUTF8String:argv[1]];
        NSString *source = [NSString stringWithContentsOfFile:path
                                                    encoding:NSUTF8StringEncoding
                                                       error:&error];
        if (!source)
        {
            fprintf(stderr, "read failed: %s\n", error.localizedDescription.UTF8String);
            return 1;
        }

        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        id<MTLLibrary> library = [device newLibraryWithSource:source options:nil error:&error];
        if (!library)
        {
            fprintf(stderr, "Metal compile failed: %s\n", error.localizedDescription.UTF8String);
            return 1;
        }
        id<MTLFunction> function = [library newFunctionWithName:@"main0"];
        id<MTLComputePipelineState> pipeline =
            [device newComputePipelineStateWithFunction:function error:&error];
        if (!pipeline)
        {
            fprintf(stderr, "pipeline failed: %s\n", error.localizedDescription.UTF8String);
            return 1;
        }

        const NSUInteger threadCount = 4;
        id<MTLBuffer> output = [device newBufferWithLength:threadCount * 4 * sizeof(float)
                                                   options:MTLResourceStorageModeShared];
        memset(output.contents, 0, output.length);
        id<MTLCommandQueue> queue = [device newCommandQueue];
        id<MTLCommandBuffer> command = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:output offset:0 atIndex:0];
        [encoder dispatchThreads:MTLSizeMake(threadCount, 1, 1)
             threadsPerThreadgroup:MTLSizeMake(threadCount, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted)
        {
            fprintf(stderr, "dispatch failed: %s\n", command.error.localizedDescription.UTF8String);
            return 1;
        }

        float *values = output.contents;
        int passed = 1;
        for (NSUInteger lane = 0; lane < threadCount; lane++)
        {
            float dx = values[lane * 4];
            float dy = values[lane * 4 + 1];
            float width = values[lane * 4 + 2];
            passed &= dx == 1.0f && dy == 2.0f && width == 3.0f;
        }
        printf("device: %s\n", device.name.UTF8String);
        printf("pipeline_thread_execution_width: %lu\n",
               (unsigned long)pipeline.threadExecutionWidth);
        printf("linear_dfdx: %s\n", passed ? "pass" : "fail");
        printf("linear_dfdy: %s\n", passed ? "pass" : "fail");
        printf("linear_fwidth: %s\n", passed ? "pass" : "fail");
        return passed ? 0 : 2;
    }
}
