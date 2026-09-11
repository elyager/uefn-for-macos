/* Exercise Metal primitives relevant to the three missing SM 6.6 predicates. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdint.h>

static id<MTLComputePipelineState> make_pipeline(
    id<MTLDevice> device, id<MTLLibrary> library, NSString *name)
{
    NSError *error = nil;
    id<MTLFunction> function = [library newFunctionWithName:name];
    if (!function)
    {
        fprintf(stderr, "Metal function missing: %s\n", name.UTF8String);
        return nil;
    }
    id<MTLComputePipelineState> pipeline =
        [device newComputePipelineStateWithFunction:function error:&error];
    if (!pipeline)
        fprintf(stderr, "Metal pipeline failed for %s: %s\n",
                name.UTF8String, error.localizedDescription.UTF8String);
    return pipeline;
}

static int dispatch(id<MTLDevice> device, id<MTLComputePipelineState> pipeline,
                    id<MTLBuffer> output, NSUInteger threads)
{
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:output offset:0 atIndex:0];
    [encoder dispatchThreads:MTLSizeMake(threads, 1, 1)
         threadsPerThreadgroup:MTLSizeMake(threads, 1, 1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted)
    {
        fprintf(stderr, "Metal dispatch failed: %s\n",
                command.error.localizedDescription.UTF8String);
        return 0;
    }
    return 1;
}

static int source_compiles(id<MTLDevice> device, NSString *source)
{
    NSError *error = nil;
    return [device newLibraryWithSource:source options:nil error:&error] != nil;
}

int main(void)
{
    @autoreleasepool
    {
        const NSUInteger thread_count = 64;
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        NSError *error = nil;
        int lane_mapping = 1;
        int quad_derivatives = 1;
        int atomic_minimum = 0;

        if (!device)
        {
            fprintf(stderr, "No Metal device\n");
            return 1;
        }

        NSString *source =
            @"#include <metal_stdlib>\n"
             "using namespace metal;\n"
             "kernel void subgroup_and_quad(device float4 *out [[buffer(0)]],\n"
             "                              uint tid [[thread_position_in_grid]],\n"
             "                              uint lane [[thread_index_in_simdgroup]],\n"
             "                              uint width [[threads_per_simdgroup]])\n"
             "{\n"
             "    uint q = lane & 3u;\n"
             "    float x = float(q & 1u);\n"
             "    float y = float(q >> 1u);\n"
             "    float peer_x = simd_shuffle_xor(x, 1);\n"
             "    float peer_y = simd_shuffle_xor(y, 2);\n"
             "    float dx = (q & 1u) ? x - peer_x : peer_x - x;\n"
             "    float dy = (q & 2u) ? y - peer_y : peer_y - y;\n"
             "    out[tid] = float4(dx, dy, float(lane), float(width));\n"
             "}\n"
             "kernel void atomic_minimum(device atomic_ulong *value [[buffer(0)]],\n"
             "                           uint tid [[thread_position_in_grid]])\n"
             "{ atomic_min_explicit(value, ulong(100 - tid), memory_order_relaxed); }\n";
        id<MTLLibrary> library = [device newLibraryWithSource:source options:nil error:&error];
        if (!library)
        {
            fprintf(stderr, "Metal compile failed: %s\n", error.localizedDescription.UTF8String);
            return 1;
        }
        id<MTLComputePipelineState> subgroup_pipeline =
            make_pipeline(device, library, @"subgroup_and_quad");
        id<MTLComputePipelineState> atomic_pipeline =
            make_pipeline(device, library, @"atomic_minimum");
        if (!subgroup_pipeline || !atomic_pipeline)
            return 1;

        id<MTLBuffer> subgroup_output =
            [device newBufferWithLength:thread_count * 4 * sizeof(float)
                                 options:MTLResourceStorageModeShared];
        if (!dispatch(device, subgroup_pipeline, subgroup_output, thread_count))
            return 1;
        float *values = subgroup_output.contents;
        uint32_t observed_width = (uint32_t)values[3];
        lane_mapping = observed_width > 0;
        for (NSUInteger i = 0; i < thread_count; i++)
        {
            uint32_t expected_lane = observed_width ? (uint32_t)(i % observed_width) : 0;
            lane_mapping &= (uint32_t)values[i * 4 + 2] == expected_lane &&
                (uint32_t)values[i * 4 + 3] == observed_width;
            quad_derivatives &= values[i * 4] == 1.0f && values[i * 4 + 1] == 1.0f;
        }

        id<MTLBuffer> atomic_output =
            [device newBufferWithLength:sizeof(uint64_t) options:MTLResourceStorageModeShared];
        *(uint64_t *)atomic_output.contents = 1000;
        if (!dispatch(device, atomic_pipeline, atomic_output, thread_count))
            return 1;
        atomic_minimum = *(uint64_t *)atomic_output.contents == 37;

        NSString *native_compute_derivative =
            @"#include <metal_stdlib>\nusing namespace metal;\n"
             "kernel void test(device float *out [[buffer(0)]], "
             "uint tid [[thread_position_in_grid]]) { out[tid] = dfdx(float(tid)); }\n";
        NSString *atomic_fetch_add =
            @"#include <metal_stdlib>\nusing namespace metal;\n"
             "kernel void test(device atomic_ulong *value [[buffer(0)]]) "
             "{ atomic_fetch_add_explicit(value, ulong(1), memory_order_relaxed); }\n";
        int native_derivative_available = source_compiles(device, native_compute_derivative);
        int atomic_fetch_add_available = source_compiles(device, atomic_fetch_add);

        printf("device: %s\n", device.name.UTF8String);
        printf("pipeline_thread_execution_width: %lu\n",
               (unsigned long)subgroup_pipeline.threadExecutionWidth);
        printf("observed_threads_per_simdgroup: %u\n", observed_width);
        printf("lane_mapping_consistent: %s\n", lane_mapping ? "pass" : "fail");
        printf("quad_derivative_shuffle: %s\n", quad_derivatives ? "pass" : "fail");
        printf("atomic_ulong_minimum: %s\n", atomic_minimum ? "pass" : "fail");
        printf("native_compute_dfdx: %s\n",
               native_derivative_available ? "available" : "unavailable");
        printf("atomic_ulong_fetch_add: %s\n",
               atomic_fetch_add_available ? "available" : "unavailable");

        return lane_mapping && quad_derivatives && atomic_minimum &&
            observed_width == subgroup_pipeline.threadExecutionWidth ? 0 : 2;
    }
}
