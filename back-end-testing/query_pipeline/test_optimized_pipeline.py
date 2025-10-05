#!/usr/bin/env python3
"""
Test script for the optimized query pipeline with research integration.
Demonstrates the single-request verification and Tavily search capabilities.
"""

import asyncio
import os
from pipeline import QueryPipeline


async def test_optimized_pipeline():
    """Test the optimized pipeline with research integration."""
    
    # Initialize the pipeline
    pipeline = QueryPipeline(
        max_retries=2,
        verification_threshold=0.7,
        enable_research=True,
        max_research_iterations=2
    )
    
    # Test queries that might benefit from additional research
    test_queries = [
        "What are the latest developments in quantum computing as of 2024?",
        "What are the current trends in renewable energy technology?",
        "What are the most recent findings about climate change impacts?",
        "What are the latest developments in artificial intelligence safety?",
        "What are the current best practices for cybersecurity in 2024?"
    ]
    
    print("🚀 Testing Optimized Query Pipeline with Research Integration")
    print("=" * 70)
    
    for i, query in enumerate(test_queries, 1):
        print(f"\n📝 Test {i}: {query}")
        print("-" * 50)
        
        try:
            # Process the query
            result = await pipeline.query(query)
            
            # Display results
            print(f"✅ Answer: {result['answer'][:200]}...")
            print(f"🎯 Confidence: {result['confidence']:.2f}")
            print(f"🔍 Verified: {result['verification']['is_valid']}")
            print(f"📊 Verification Confidence: {result['verification']['confidence']:.2f}")
            
            # Research information
            if result['research']['iterations'] > 0:
                print(f"🔬 Research Iterations: {result['research']['iterations']}")
                print(f"📚 Additional Sources: {result['research']['additional_sources']}")
                print(f"📖 Research Documents Found: {result['research']['documents_found']}")
                if result['research']['queries']:
                    print(f"🔎 Research Queries: {result['research']['queries']}")
            
            # Performance metrics
            print(f"⚡ Total Time: {result['performance']['total_time']:.2f}s")
            print(f"🔄 Retry Count: {result['performance']['retry_count']}")
            print(f"📚 Total Sources: {result['sources']['total']}")
            
            # Verification details
            if result['verification']['issues']:
                print(f"⚠️  Issues: {result['verification']['issues']}")
            if result['verification']['recommendations']:
                print(f"💡 Recommendations: {result['verification']['recommendations']}")
            
        except Exception as e:
            print(f"❌ Error processing query: {e}")
        
        print("\n" + "=" * 70)


async def test_verification_optimization():
    """Test the verification optimization by comparing timing."""
    
    print("\n🔬 Testing Verification Optimization")
    print("=" * 50)
    
    # Initialize pipeline with research disabled for comparison
    pipeline_no_research = QueryPipeline(
        max_retries=1,
        verification_threshold=0.7,
        enable_research=False
    )
    
    # Initialize pipeline with research enabled
    pipeline_with_research = QueryPipeline(
        max_retries=1,
        verification_threshold=0.7,
        enable_research=True,
        max_research_iterations=1
    )
    
    test_query = "What are the latest developments in quantum computing?"
    
    print(f"📝 Test Query: {test_query}")
    
    # Test without research
    print("\n🧪 Testing WITHOUT Research Integration:")
    start_time = asyncio.get_event_loop().time()
    result_no_research = await pipeline_no_research.query(test_query)
    time_no_research = asyncio.get_event_loop().time() - start_time
    
    print(f"   ⏱️  Time: {time_no_research:.2f}s")
    print(f"   ✅ Verified: {result_no_research['verification']['is_valid']}")
    print(f"   📊 Confidence: {result_no_research['verification']['confidence']:.2f}")
    
    # Test with research
    print("\n🔬 Testing WITH Research Integration:")
    start_time = asyncio.get_event_loop().time()
    result_with_research = await pipeline_with_research.query(test_query)
    time_with_research = asyncio.get_event_loop().time() - start_time
    
    print(f"   ⏱️  Time: {time_with_research:.2f}s")
    print(f"   ✅ Verified: {result_with_research['verification']['is_valid']}")
    print(f"   📊 Confidence: {result_with_research['verification']['confidence']:.2f}")
    print(f"   🔬 Research Iterations: {result_with_research['research']['iterations']}")
    print(f"   📚 Additional Sources: {result_with_research['research']['additional_sources']}")
    
    # Comparison
    time_diff = time_with_research - time_no_research
    print(f"\n📈 Time Difference: {time_diff:+.2f}s")
    print(f"📊 Confidence Improvement: {result_with_research['verification']['confidence'] - result_no_research['verification']['confidence']:+.2f}")


async def main():
    """Main test function."""
    
    # Check if Tavily API key is available
    if not os.getenv("TAVILY_API_KEY"):
        print("⚠️  TAVILY_API_KEY not found in environment variables.")
        print("   Research integration will be disabled.")
        print("   Set TAVILY_API_KEY to enable web search capabilities.")
    
    print("🧪 Starting Optimized Pipeline Tests")
    print("=" * 70)
    
    # Test basic functionality
    await test_optimized_pipeline()
    
    # Test verification optimization
    await test_verification_optimization()
    
    print("\n🎉 All tests completed!")


if __name__ == "__main__":
    # Run the tests
    asyncio.run(main())





